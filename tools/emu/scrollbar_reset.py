# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's scrollbar reset FUN_004fd830 (scrollbar_reset) against a
model written from its disassembly.

Run: cd tools/emu && ./.venv/bin/python scrollbar_reset.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: 004fd830

    004fd830  CMP dword ptr [ECX],0x8        ; fastcall ECX a control
    004fd833  JZ 0x004fd851
    004fd835  PUSH 0x3b                      ; its line, for any other kind
    004fd837  CALL 0x00408090                ; hands back a value it is pushed on
    004fd83c  PUSH EAX
    004fd83d  PUSH 0x6cc837                  ; the empty file name
    004fd842  CALL 0x00408a60                ; the unrecoverable internal error
    004fd847  ADD ESP,0xc                    ; the caller cleans all three words
    004fd84a  PUSH -0x1
    004fd84c  CALL 0x00681e09                ; exit(-1): game.exe does not pass this
    004fd851  MOV dword ptr [ECX + 0x30],0x0
    004fd858  RET

(`Disasm 004FD830..004FD860`, 40 bytes, read on 2026-12-21.) The kind this one serves
is 8, not the 5 of the scrollbar getters and setters at 0x507exx (verified
tools/emu/scrollbar_range.py, scrollbar_pos.py and scrollbar_step.py), and the compare
again takes the whole dword at +0. It writes a zero to +0x30, the field src-frontier.md:90
and names.tsv:1700 name, touches nothing else and never writes EAX, so a caller's value
comes back as it went.

`XrefsTo 004fd830` lists three sites: 0x43b14c in `FUN_0043b080`, 0x43a2f2 in
`FUN_0043a2b0` and 0x4300f8 in `FUN_0042ffe0`. names.tsv:1700 named the middle one
`FUN_0043a0d0`; the site is inside `FUN_0043a2b0`, as game-calls.tsv already has it.

A case lays out a control block filled with a pattern and calls with it in ECX. The
observables are the helper calls seen (each with its arguments), EAX at this function's
`RET`, ECX/EDX there, EBX/ESI/EDI/EBP, ESP, EIP == emu.RET_MAGIC and every byte of the
block afterwards, so both the zeroed word and every field left alone show.
`--mutation-check` plants one defect at a time in the model: `error_path_skipped`,
`line_number_up`, `site_not_passed_on`, `exit_value_zeroed`, `kind_low_byte_matched`,
`writes_a_one`, `writes_the_other_field`, `field_left_alone` and `ret_leaves_a_word`.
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
FUNC = 0x4FD830
KIND = 8                            # the control kind this reset serves, CMP dword ptr [ECX],0x8
ADDRESS_HELPER = 0x408090           # hands back a value for the error path to push
REPORT = 0x408A60                   # the unrecoverable internal error
TEXT = 0x6CC837                     # DAT_006cc837, the empty file name
FATAL_EXIT = 0x681E09               # exit(-1); hooked, so it hands a value back
LINE = 0x3B                         # the line this error path pushes
KIND_OFF = 0x0                      # the control's kind word
RESET_OFF = 0x30                    # the field it zeroes
NEIGHBOUR_OFF = 0x34                # the field after it, for a wrong-offset defect
BLOCK_SIZE = 0x60

MASK32 = 0xFFFFFFFF
ADDRESS_RETURN = 0x4FD83C           # what the site helper hands back
EXIT_RETURN = 0xF00DBEEF            # what the exit hook hands back
SP_TOP = emu.STACK + emu.STACK_SIZE - 0x1000   # where emu.Emu.call starts
INCOMING_EAX = 0x0DD4BEEF           # a caller's EAX, which this function keeps


def fill(size, step):
    """The bytes a block holds before its own fields: enough that any write shows."""
    return bytearray((step + 0x1F * offset) & 0xFF for offset in range(size))


class Case:
    """One control: its kind word and the value its reset field already held."""

    def __init__(self, kind=KIND, before=0):
        self.kind = kind & MASK32
        self.before = before & MASK32

    def __repr__(self):
        return f"kind={self.kind:#x}, [ctrl+0x30]={self.before:#x}"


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
        """Lay out a control block and call FUN_004fd830 on it."""
        machine = self.machine
        block = machine.alloc(BLOCK_SIZE + 16)
        machine.mu.mem_write(block, bytes(fill(BLOCK_SIZE, 0x5B)))
        machine.w32(block + KIND_OFF, case.kind)
        machine.w32(block + RESET_OFF, case.before)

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
    """What the reset does: control +0x30 becomes 0 for a kind-8 control, after the
    internal error of line LINE for any other kind. EAX keeps what came in."""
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
    block[RESET_OFF:RESET_OFF + 4] = case.before.to_bytes(4, "little")
    if mutation == "writes_the_other_field":             # +0x34, the field after it
        where = NEIGHBOUR_OFF
    elif mutation == "field_left_alone":                 # a port that skips the store
        where = None
    else:
        where = RESET_OFF
    if where is not None:
        stored = 1 if mutation == "writes_a_one" else 0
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
    "kind_low_byte_matched", "writes_a_one", "writes_the_other_field", "field_left_alone",
    "ret_leaves_a_word",
)

KEYS = ("calls", "eax", "ecx", "edx", "ebx", "esi", "edi", "ebp", "esp", "eip", "block")


def fixed_cases():
    """A control whose reset field already holds something, then the kinds that raise
    beside it (one whose low byte is 8) and a negative kind."""
    return (
        Case(KIND, 0),
        Case(KIND, 1),
        Case(KIND, 0x7FFFFFFF),
        Case(KIND, MASK32),                              # a field that looked like a count
        Case(0x108, 0x10),                               # the low byte of another kind is 8
        Case(5, 0x10),                                   # a scrollbar control, not this one
        Case(MASK32, 3),                                 # a negative kind
    )


def random_case(rng):
    kind = rng.choice((KIND, KIND, 0, 5, 8, 0x108, rng.getrandbits(32)))
    before = rng.choice((0, 1, 0x7FFFFFFF, MASK32, rng.getrandbits(32)))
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
    print(f"ok: {max(args.count, len(fixed_cases()))} cases for FUN_{FUNC:08x} scrollbar_reset")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()