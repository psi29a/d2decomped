# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's default-handler store FUN_004fda50 (scrollbar_set_default_cb)
against a model written from its disassembly.

Run: cd tools/emu && ./.venv/bin/python scrollbar_default_cb.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: 004fda50

    004fda50  CMP dword ptr [ECX],0x8        ; fastcall ECX a control
    004fda53  JZ 0x004fda71
    004fda55  PUSH 0x45                      ; its line, for any other kind
    004fda57  CALL 0x00408090                ; hands back a value it is pushed on
    004fda5c  PUSH EAX
    004fda5d  PUSH 0x6cc837                  ; the empty file name
    004fda62  CALL 0x00408a60                ; the unrecoverable internal error
    004fda67  ADD ESP,0xc                    ; the caller cleans all three words
    004fda6a  PUSH -0x1
    004fda6c  CALL 0x00681e09                ; exit(-1): game.exe does not pass this
    004fda71  MOV dword ptr [ECX + 0x20],0x4fd8f0
    004fda78  RET

(`Disasm 004FDA50..004FDB00`, 80 bytes, read on 2026-12-21.) The kind it serves is 8, as
in its neighbour FUN_004fd830 (tools/emu/scrollbar_reset.py), and the compare takes the
whole dword at +0. It stores an address, not a value: the constant `0x4fd8f0` into +0x20,
the handler slot src-frontier.md:93 and names.tsv:1704 name. It touches nothing else and
never writes EAX, so a caller's value comes back as it went. The error path is the one its
neighbours share, at line 0x45 this time; exit(-1) is hooked here, so the store after it
runs and stays observable.

The stored address is FUN_004fd8f0 (`Disasm 004FD8F0..004FD970`): fastcall ECX a control,
kind 8 at line 0x6a, then the word at +0x8 tested against DAT_006ce270 and DAT_006ce268 —
either zero and it answers 0 — after which it calls [DAT_006cc260] with that word, runs the
control's +0x34 callback on a frame holding the control when +0x34 is set, adds the word to
DAT_00841b74 and answers 1.

`XrefsTo 004fda50` lists three sites: 0x43b153 in `FUN_0043b080`, 0x43a2f9 in
`FUN_0043a2b0` and 0x430103 in `FUN_0042ffe0`, each seven bytes after the call to
FUN_004fd830 at the three sites of that function.

A case lays out a control block filled with a pattern and calls with it in ECX. The
observables are the helper calls seen (each with its arguments), EAX at this function's
`RET`, ECX/EDX there, EBX/ESI/EDI/EBP, ESP, EIP == emu.RET_MAGIC and every byte of the
block afterwards, so both the stored address and every field left alone show.
`--mutation-check` plants one defect at a time in the model: `error_path_skipped`,
`line_number_up`, `site_not_passed_on`, `exit_value_zeroed`, `kind_low_byte_matched`,
`handler_neighbour`, `handler_zeroed`, `store_from_the_other_field`, `field_left_alone` and
`ret_leaves_a_word`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EBP, UC_X86_REG_EBX, UC_X86_REG_ECX,
                               UC_X86_REG_EDX, UC_X86_REG_EIP, UC_X86_REG_ESI,
                               UC_X86_REG_EDI, UC_X86_REG_ESP)

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x4FDA50
KIND = 8                            # the control kind this store serves, CMP dword ptr [ECX],0x8
ADDRESS_HELPER = 0x408090           # hands back a value for the error path to push
REPORT = 0x408A60                   # the unrecoverable internal error
TEXT = 0x6CC837                     # DAT_006cc837, the empty file name
FATAL_EXIT = 0x681E09               # exit(-1); hooked, so it hands a value back
LINE = 0x45                         # the line this error path pushes
DEFAULT_CB = 0x4FD8F0               # the address stored at +0x20
KIND_OFF = 0x0                      # the control's kind word
CB_OFF = 0x20                       # the control's handler slot
NEIGHBOUR_OFF = 0x30                # the field next door, which FUN_004fd830 zeroes
BLOCK_SIZE = 0x60

MASK32 = 0xFFFFFFFF
ADDRESS_RETURN = 0x4FDA5C           # what the site helper hands back
EXIT_RETURN = 0xF00DBEEF            # what the exit hook hands back
SP_TOP = emu.STACK + emu.STACK_SIZE - 0x1000   # where emu.Emu.call starts
INCOMING_EAX = 0x0DD4BEEF           # a caller's EAX, which this function keeps


def fill(size, step):
    """The bytes a block holds before its own fields: enough that any write shows."""
    return bytearray((step + 0x1F * offset) & 0xFF for offset in range(size))


class Case:
    """One control: its kind word and the handler slot's value before the call."""

    def __init__(self, kind=KIND, before=0):
        self.kind = kind & MASK32
        self.before = before & MASK32

    def __repr__(self):
        return f"kind={self.kind:#x}, [ctrl+0x20]={self.before:#x}"


class Rig:
    """One emulator; the three error-path helpers are hooked."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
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
        """FUN_00681e09: exit(-1), which game.exe does not pass; hand a value back so
        the store after it stays visible."""
        self.calls.append(("exit", self.stack_words(machine, 1)))
        return EXIT_RETURN

    def run(self, case):
        """Lay out a control block and call FUN_004fda50 on it."""
        machine = self.machine
        block = machine.alloc(BLOCK_SIZE + 16)
        machine.mu.mem_write(block, bytes(fill(BLOCK_SIZE, 0x5B)))
        machine.w32(block + KIND_OFF, case.kind)
        machine.w32(block + CB_OFF, case.before)

        self.calls.clear()
        returned = machine.call(FUNC, ecx=block, regs={"eax": INCOMING_EAX}, limit=1000)
        read = machine.mu.reg_read
        return {
            "control": block,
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
            "block": bytes(machine.read(block, BLOCK_SIZE)),
        }


def model(case, got, mutation=None):
    """What this store does: control +0x20 becomes FUN_004fd8f0 for a kind-8 control,
    after the internal error of line LINE for any other kind. EAX keeps what came in."""
    if mutation == "error_path_skipped":                 # the kind compare dropped
        calls = ()
    elif case.kind == KIND or (mutation == "kind_low_byte_matched" and case.kind & 0xFF == KIND):
        calls = ()
    else:
        calls = (
            ("site", (LINE + 1 if mutation == "line_number_up" else LINE,)),
            ("report", (TEXT, 0 if mutation == "site_not_passed_on" else ADDRESS_RETURN)),
            ("exit", (0 if mutation == "exit_value_zeroed" else MASK32,)),
        )

    block = bytearray(fill(BLOCK_SIZE, 0x5B))
    block[KIND_OFF:KIND_OFF + 4] = case.kind.to_bytes(4, "little")
    block[CB_OFF:CB_OFF + 4] = case.before.to_bytes(4, "little")
    if mutation == "store_from_the_other_field":         # +0x30, the field next door
        where = NEIGHBOUR_OFF
    elif mutation == "field_left_alone":                 # a port that skips the store
        where = None
    else:
        where = CB_OFF
    if where is not None:
        if mutation == "handler_zeroed":
            stored = 0
        elif mutation == "handler_neighbour":            # another control's handler
            stored = DEFAULT_CB + 0x10
        else:
            stored = DEFAULT_CB
        block[where:where + 4] = stored.to_bytes(4, "little")

    return {
        "control": got["control"],
        "calls": calls,
        # EAX is never written here: it keeps a caller's value, or the exit's.
        "eax": EXIT_RETURN if calls else INCOMING_EAX,
        "ecx": got["control"],
        "edx": 0,
        "ebx": 0,
        "esi": 0,
        "edi": 0,
        "ebp": 0,
        "esp": SP_TOP + (4 if mutation == "ret_leaves_a_word" else 0),
        "eip": emu.RET_MAGIC,
        "block": bytes(block),
    }


MUTATIONS = (
    "error_path_skipped", "line_number_up", "site_not_passed_on", "exit_value_zeroed",
    "kind_low_byte_matched", "handler_neighbour", "handler_zeroed",
    "store_from_the_other_field", "field_left_alone", "ret_leaves_a_word",
)

KEYS = ("calls", "eax", "ecx", "edx", "ebx", "esi", "edi", "ebp", "esp", "eip", "block")


def fixed_cases():
    """A control whose handler slot already holds this callback, then values that could
    pass for a count or an address, and the kinds that raise beside it."""
    return (
        Case(KIND, DEFAULT_CB),                          # the store changes nothing here
        Case(KIND, 0),
        Case(KIND, 1),
        Case(KIND, 0x7FFFFFFF),
        Case(KIND, MASK32),                              # a slot that looked like a count
        Case(0x108, DEFAULT_CB + 0x10),                  # the low byte of another kind is 8
        Case(5, 0x4FD860),                               # a scrollbar control's own handler
        Case(MASK32, 3),                                 # a negative kind
    )


def random_case(rng):
    kind = rng.choice((KIND, KIND, 0, 5, 8, 0x108, rng.getrandbits(32)))
    before = rng.choice((0, 1, DEFAULT_CB, MASK32, rng.getrandbits(32)))
    return Case(kind, before)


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
    print(f"ok: {max(args.count, len(fixed_cases()))} cases for FUN_{FUNC:08x} scrollbar_set_default_cb")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()