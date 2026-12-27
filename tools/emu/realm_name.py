# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's realm name lookup FUN_00430b50 against a model written from its
disassembly.

Run: cd tools/emu && ./.venv/bin/python realm_name.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: 00430b50

    00430b50  MOV EAX,dword ptr [0x00779988]   ; the realm entry array
    00430b55  MOV EAX,dword ptr [EAX + ECX*0x4]
    00430b58  TEST EAX,EAX                     ; that entry must exist
    00430b5a  JNZ 0x00430b7b
    00430b5c  PUSH 0x115c                      ; its line, for a missing entry
    00430b61  CALL 0x00408090                  ; hands back a value it is pushed on
    00430b66  PUSH EAX
    00430b67  PUSH 0x6cc837                    ; the empty file name
    00430b6c  CALL 0x00408a60                  ; the unrecoverable internal error
    00430b71  ADD ESP,0xc                      ; the caller cleans all three words
    00430b74  PUSH -0x1
    00430b76  CALL 0x00681e09                  ; exit(-1): game.exe does not pass this
    00430b7b  MOV EAX,dword ptr [EAX]          ; the entry's first word
    00430b7d  RET

(`Disasm 00430B50..00430C00`, 176 bytes, read on 2026-12-21; the function ends at the `RET`
of 0x430b7d and 0x430bb0 starts the next one.) Fastcall ECX an index: it takes the entry at
DAT_00779988[index], which must not be zero, and answers that entry's first word. There is
no bound on the index — the array is walked as `[base + ECX*4]` — and nothing else is
written, so a caller's registers come back as they went.

A missing entry raises the internal error of line 0x115c and calls exit(-1); the load after
it reads through EAX, which game.exe never reaches because exit does not return. The harness
maps the first page and has that stub answer 0, so the fall-through can be observed: the
answer is then whatever address 0 holds.

`XrefsTo 00430b50` lists three sites: 0x437a2e in `FUN_00437a20`, 0x43a3f0 in
`FUN_0043a2b0` and 0x43b399 in `FUN_0043b080`. names.tsv:413, src-frontier.md:28 and the
neighbouring realm_list_add.py / realm_count.py oracles name this lookup.

A case lays out an entry array of pointers to pattern-filled entry blocks and plants it at
DAT_00779988, then calls with an index in ECX. The observables are the helper calls seen
(each with its arguments), EAX at the `RET`, ECX/EDX there, EBX/ESI/EDI/EBP, ESP, EIP ==
emu.RET_MAGIC and every byte of the array and of each entry block.
`--mutation-check` plants one defect at a time in the model: `error_path_skipped`,
`line_number_up`, `site_not_passed_on`, `exit_value_zeroed`, `index_scaled_wrong`,
`answers_the_pointer_itself`, `reads_the_next_word`, `null_tested_on_the_array` and
`ret_leaves_a_word`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn import UC_PROT_ALL
from unicorn.x86_const import (UC_X86_REG_EBP, UC_X86_REG_EBX, UC_X86_REG_ECX,
                               UC_X86_REG_EDX, UC_X86_REG_EIP, UC_X86_REG_ESI,
                               UC_X86_REG_EDI, UC_X86_REG_ESP)

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x430B50
ENTRIES = 0x779988                    # DAT_00779988, the realm entry array
ADDRESS_HELPER = 0x408090             # hands back a value for the error path to push
REPORT = 0x408A60                     # the unrecoverable internal error
TEXT = 0x6CC837                       # DAT_006cc837, the empty file name
FATAL_EXIT = 0x681E09                 # exit(-1); hooked, so it hands a value back
LINE = 0x115C                         # the line this error path pushes
ENTRY_MASK = 0x5A5A0000               # a case's token becomes the entry's first word
NEXT_WORD_OFF = 4                     # the word after it, for a wrong-offset defect
ARRAY_LENGTH = 8                      # entries planted per case
SLOT_SLACK = 32                       # zeroed slots past them: an index there is missing too
ENTRY_SIZE = 0x20                     # each entry block, pattern-filled

MASK32 = 0xFFFFFFFF
ADDRESS_RETURN = 0x430B57             # what the site helper hands back
# The load after a hooked exit() reads through EAX, which that stub leaves holding its own
# answer: handing back 0 makes it read the mapped first page, so the run reaches its end.
EXIT_RETURN = 0                        # what the exit hook hands back
SP_TOP = emu.STACK + emu.STACK_SIZE - 0x1000   # where emu.Emu.call starts


def fill(size, step):
    """The bytes a block holds before its own fields: enough that any write shows."""
    return bytearray((step + 0x1F * offset) & 0xFF for offset in range(size))


class Case:
    """One realm entry array: what each of its slots holds, and the index looked up."""

    def __init__(self, words, index=0):
        self.words = tuple(word & MASK32 for word in words)
        self.index = index & MASK32

    def __repr__(self):
        return f"entries={[f'{word:#x}' for word in self.words]}, index={self.index:#x}"


class Rig:
    """One emulator; the three error-path helpers are hooked and page 0 is mapped."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        # The code after a hooked exit() reads through a missing entry; mapping the first
        # page lets that run finish so its answer is observable too.
        self.machine.mu.mem_map(0x0, 0x1000, UC_PROT_ALL)
        self.calls = []
        # Both callees leave their arguments for ADD ESP,0xc to clean, so neither pops:
        # exit's PUSH -1 is the one word it consumes on its way out.
        self.machine.hook(ADDRESS_HELPER, self.on_site, 0)
        self.machine.hook(REPORT, self.on_report, 0)
        self.machine.hook(FATAL_EXIT, self.on_exit, 1)

    def stack_words(self, machine, count):
        """The words a hooked callee was handed."""
        base = machine.mu.reg_read(UC_X86_REG_ESP) + 4
        return tuple(machine.r32(base + 4 * index) for index in range(count))

    def on_site(self, machine):
        """FUN_00408090: the error path's line goes in, a value comes back."""
        self.calls.append(("site", self.stack_words(machine, 1)))
        return ADDRESS_RETURN

    def on_report(self, machine):
        """FUN_00408a60: the empty file name first, then what FUN_00408090 returned."""
        self.calls.append(("report", self.stack_words(machine, 2)))
        return 0

    def on_exit(self, machine):
        """FUN_00681e09: exit(-1), which game.exe does not pass. The stub's answer is what
        EAX holds when the load after it runs, so 0 reads the mapped first page."""
        self.calls.append(("exit", self.stack_words(machine, 1)))
        return EXIT_RETURN

    def plant(self, case):
        """An entry block per present slot and the array of pointers to them; a missing slot
        holds zero. Each entry answers the word this derives from its case."""
        machine = self.machine
        # Slack past the planted slots, zeroed: an index beyond them reads a missing entry.
        array = machine.alloc((ARRAY_LENGTH + SLOT_SLACK) * 4 + 16)
        entries = []
        slots = []
        for index in range(ARRAY_LENGTH):
            token = case.words[index] if index < len(case.words) else 0
            block = machine.alloc(ENTRY_SIZE + 16)
            first = (token ^ ENTRY_MASK) & MASK32         # what this entry answers
            machine.mu.mem_write(block, bytes(fill(ENTRY_SIZE, 0x5B)))
            machine.w32(block, first)
            machine.w32(block + NEXT_WORD_OFF, (first ^ 0x11) & MASK32)
            entries.append((block, first))
            slots.append(block if token else 0)
            machine.w32(array + 4 * index, block if token else 0)
        self.entries = tuple(entries)
        self.slots = tuple(slots)
        machine.w32(ENTRIES, array)
        self.entry_images = tuple(bytes(machine.read(block, ENTRY_SIZE)) for block, _ in entries)
        return array

    def run(self, case):
        """Plant the array and call FUN_00430b50 with the index in ECX."""
        machine = self.machine
        array = self.plant(case)
        self.calls.clear()
        returned = machine.call(FUNC, ecx=case.index, limit=1000)
        read = machine.mu.reg_read
        return {
            "slots": self.slots,
            "array": array,
            "entries": self.entries,
            "calls": tuple(self.calls),
            "eax": returned,
            "ecx": read(UC_X86_REG_ECX),
            "edx": read(UC_X86_REG_EDX),
            "ebx": read(UC_X86_REG_EBX),
            "esi": read(UC_X86_REG_ESI),
            "edi": read(UC_X86_REG_EDI),
            "ebp": read(UC_X86_REG_EBP),
            "esp": read(UC_X86_REG_ESP),
            "eip": read(UC_X86_REG_EIP),
            "array_after": bytes(machine.read(array, ARRAY_LENGTH * 4)),
            "entries_before": self.entry_images,
            "entries_after": tuple(bytes(machine.read(block, ENTRY_SIZE))
                                   for block, _ in self.entries),
        }


def model(case, got, mutation=None):
    """What the lookup does: DAT_00779988[index] must be an entry, and its first word is
    the answer. A missing slot raises at line LINE and then answers 0 through the null."""
    # index_scaled_wrong indexes at twice the offset, reading a neighbouring slot.
    slot = (case.index * 2) % ARRAY_LENGTH if mutation == "index_scaled_wrong" else case.index
    slot_word = case.words[slot] if slot < len(case.words) else 0
    entry = got["entries"][slot] if slot < len(got["entries"]) else None
    missing = slot_word == 0 or entry is None

    if missing and mutation == "null_tested_on_the_array":
        # A port that tests the array pointer rather than the slot skips the raise and
        # reads through the missing entry all the same.
        calls = ()
        answer = 0
    elif missing:
        calls = () if mutation == "error_path_skipped" else (
            ("site", (LINE + 1 if mutation == "line_number_up" else LINE,)),
            ("report", (TEXT, 0 if mutation == "site_not_passed_on" else ADDRESS_RETURN)),
            ("exit", (0 if mutation == "exit_value_zeroed" else MASK32,)),
        )
        answer = 0                                       # read through the missing entry
    else:
        calls = ()
        first = entry[1]
        if mutation == "answers_the_pointer_itself":     # the slot's own value
            answer = got["slots"][slot]
        elif mutation == "reads_the_next_word":          # a word further in
            answer = (first ^ 0x11) & MASK32
        else:
            answer = first

    array = bytearray(b"".join(slot.to_bytes(4, "little") for slot in got["slots"]))
    return {
        "calls": calls,
        "eax": answer,
        "ecx": case.index,
        "edx": 0,
        "ebx": 0,
        "esi": 0,
        "edi": 0,
        "ebp": 0,
        "esp": SP_TOP + (4 if mutation == "ret_leaves_a_word" else 0),
        "eip": emu.RET_MAGIC,
        "array_after": bytes(array),
        "entries_after": got["entries_before"],
    }


MUTATIONS = (
    "error_path_skipped", "line_number_up", "site_not_passed_on", "exit_value_zeroed",
    "index_scaled_wrong", "answers_the_pointer_itself", "reads_the_next_word",
    "null_tested_on_the_array", "ret_leaves_a_word",
)

KEYS = ("calls", "eax", "ecx", "edx", "ebx", "esi", "edi", "ebp", "esp", "eip", "array_after",
        "entries_after")


def fixed_cases():
    """One entry per shape this lookup can meet: the first slot, a later one, a missing
    slot, an index past the planted array and an empty array."""
    return (
        Case((0x1111, 0, 0, 0, 0, 0, 0, 0), 0),
        Case((0, 0, 0x2222, 0, 0, 0, 0, 0), 2),          # an entry further along
        Case((0, 0, 0, 0, 0, 0, 0, 0), 4),               # the slot is missing
        Case((0x3333, 0x4444, 0x5555, 0, 0, 0, 0, 0), 7),  # past the planted words
        Case((), 0),                                     # an empty array
        Case((MASK32, 1, 0x80000000, 0, 0, 0, 0, 0), 3),  # a word read as negative
        Case((0xAAAAAA, 0xBBBBBB, 0xCCCCCC, 0, 0, 0, 0, 0), 1),   # slot 2 beside slot 1
    )


def random_case(rng):
    words = tuple(rng.choice((0, rng.getrandbits(32) | 1)) for _ in range(rng.randrange(0, 9)))
    index = rng.choice((rng.randrange(0, ARRAY_LENGTH + SLOT_SLACK),
                        rng.randrange(0, ARRAY_LENGTH + SLOT_SLACK)))
    return Case(words, index)


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rng = random.Random(seed)
    cases = list(fixed_cases())
    while len(cases) < count:
        cases.append(random_case(rng))
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model(case, got, mutation)
        for key in KEYS:
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} inputs={case!r} {key}: "
                        f"got={got[key]!r} want={want[key]!r}")
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=1000)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count < 1:
        raise SystemExit("--count must be at least 1")
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    rig = Rig(str(exe))
    difference = check(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {max(args.count, len(fixed_cases()))} cases for FUN_{FUNC:08x} realm_name")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()