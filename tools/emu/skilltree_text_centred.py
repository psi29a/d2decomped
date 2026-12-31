# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's skill tree text placement FUN_004aaaa0 against a model written from its
disassembly.

Run: cd tools/emu && ./.venv/bin/python skilltree_text_centred.py --exe /path/to/game.exe
--mutation-check (no shebang; the sha256 of the exe is checked)

# gaps-runs: 004aaaa0

    004aaaa0  PUSH EBP
    004aaaa1  MOV EBP,ESP
    004aaaa3  MOV EDX,dword ptr [0x00711470] ; the screen's own measure
    004aaaa9  MOV EAX,[0x007a5220]           ; the panel's x
    004aaaae  SUB EAX,dword ptr [0x007a2858] ; and the offset it sits at: that difference is C
    004aaab4  PUSH 0x0                       ; the centring routine's third word is nothing
    004aaab6  PUSH ECX                       ; and its second word is whatever came in here
    004aaab7  MOV ECX,dword ptr [0x007a285c]
    004aaabd  ADD ECX,EDX                    ; that record plus the measure above
    004aaabf  MOV EDX,dword ptr [EBP + 0x8]  ; this function's own stack word
    004aaac2  LEA EDX,[ECX + EDX*0x1 + 0xfffffe20]   ; plus it, less 0x1e0
    004aaac9  PUSH EAX                       ; C is the first word
    004aaaca  LEA ECX,[EAX + -0x5a]          ; and 0x5a left of C goes in ECX
    004aaacd  CALL 0x004a7080                ; the centring routine (three stack words)
    004aaad2  POP EBP
    004aaad3  RET 0x4

(`Disasm 004AAAA0..004AAB40`, 160 bytes, read on 2026-12-21; this entry ends at the `RET 4` of
0x4aaaa0+0x33 and FUN_004aaae0 starts at 0x4aaae0.) One stack word, taken by `RET 4`, and ECX in as a
pass-through: it works out C = `[0x7a5220] − [0x7a2858]`, hands the centring routine `FUN_004a7080`
ECX = C − 0x5a, EDX = `[0x7a285c] + [0x711470] + word − 0x1e0` and the stack words C, the ECX it was
given and 0, then returns whatever that left in EAX. Only EBP is saved, so ECX and EDX come out as
those two computations leave them.

`XrefsTo 004aaaa0` lists twenty-six sites, each inside `FUN_004aace0`, and each of them a
resolved string: the
caller takes a TBL id (0x1092, 0x1087, 0x1093, 0x1094 and so on) through `FUN_00524a30` and puts its
answer in ECX under a pushed y (`Disasm 004AB060..004AB120`, at 0x4ab0a9, 0x4ab0bf and twenty-four
more). The same arithmetic sits inline just above that code at 0x4ab063 with the row offset 0x62
instead of 0x1e0. names.tsv:1249 and unnamed-frontier.md:153 name this `skilltree_text_centred`.

The oracle plants all four globals with different values, hooks the centring routine for three stack
words so its arguments can be read off, and calls with each of the y values those sites push. The
observables are the log of that one call — ECX, EDX and its three words — EAX at the end, ECX and EDX
(the two computations above), EBX/ESI/EDI/EBP/ESP/EIP. `--mutation-check` plants one defect at a time
in the model: `centred_from_the_wrong_global`, `no_subtraction`, `centre_offset_wrong`,
`row_offset_wrong`, `words_swapped`, `third_word_is_one`, `pass_through_not_passed`, `measure_ignored`,
`record_from_the_wrong_global`, `answer_clobbered`, `ebp_not_restored` and `stack_imbalanced`.

Nothing is written to memory here, so there is no block to compare: the four globals and the machine's
registers are all this function touches.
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
FUNC = 0x4AAAA0
CENTRE = 0x4A7080               # (ECX a start x, EDX a width base, three stack words)
MEASURE_GLOBAL = 0x711470       # what EDX takes first, and what the record is added to
PANEL_GLOBAL = 0x7A5220         # the panel's x, the minuend of C
OFFSET_GLOBAL = 0x7A2858        # what C subtracts
RECORD_GLOBAL = 0x7A285C        # the record added to the measure
CENTRE_OFFSET = 0x5A            # how far left of C ECX goes
ROW_OFFSET = 0x1E0              # what the row word subtracts
OTHER_WORD = 0xFEEDFACE         # planted in the wrong globals so a mistake shows

MASK32 = 0xFFFFFFFF
CENTRE_ANSWER = 0xC0FFEE01      # what a hooked centring routine answers, which is all this returns
# Registers a caller leaves behind. This function saves EBP alone.
INCOMING_EBX = 0x0B1EBAAD
INCOMING_ESI = 0x4AAAA0A
INCOMING_EDI = 0x29A0BEEF
MEASURE_VALUE = 0x64            # the screen measure this fixture plants
PANEL_VALUE = 0x320             # and the panel's x, its offset and the record's own value
OFFSET_VALUE = 0x140
RECORD_VALUE = 0x28


def mask(value):
    return value & MASK32


class Case:
    """The ECX that comes in and the one stack word this function takes."""

    def __init__(self, pass_through=0x1092, word=0x9C):
        self.pass_through = pass_through & MASK32
        self.word = word & MASK32

    def __repr__(self):
        return f"in={self.pass_through:#x} word={self.word:#x}"


class Rig:
    """One emulator; the centring routine is hooked and its three words are read off."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.calls = ()
        machine = self.machine
        for address, value in ((MEASURE_GLOBAL, MEASURE_VALUE), (PANEL_GLOBAL, PANEL_VALUE),
                               (OFFSET_GLOBAL, OFFSET_VALUE), (RECORD_GLOBAL, RECORD_VALUE)):
            machine.w32(address, value)
        # Three stack words, and it leaves them alone beyond that.
        self.machine.hook(CENTRE, lambda current: self.on_centre(current), 3)

    def on_centre(self, machine):
        read = machine.mu.reg_read
        self.calls += (("centre", read(UC_X86_REG_ECX), read(UC_X86_REG_EDX), machine.arg(0),
                        machine.arg(1), machine.arg(2)),)
        return CENTRE_ANSWER

    def run(self, case):
        """Call FUN_004aaaa0 with that pass-through and word."""
        machine = self.machine
        self.calls = ()
        eax = machine.call(FUNC, case.word, ecx=case.pass_through, limit=1000,
                           regs={"ebx": INCOMING_EBX, "esi": INCOMING_ESI, "edi": INCOMING_EDI,
                                 "ebp": 0x5A5ABEEF})
        read = machine.mu.reg_read
        return {
            "calls": self.calls,
            "eax": eax,
            "ecx": read(UC_X86_REG_ECX),
            "edx": read(UC_X86_REG_EDX),
            "ebx": read(UC_X86_REG_EBX),
            "esi": read(UC_X86_REG_ESI),
            "edi": read(UC_X86_REG_EDI),
            "ebp": read(UC_X86_REG_EBP),
            "esp": read(UC_X86_REG_ESP),
            "eip": read(UC_X86_REG_EIP),
        }


# The one stack word is taken by `RET 4`, so the stack ends where it was found.
ENTRY_SP = emu.STACK + emu.STACK_SIZE - 0x1000


def computations(case, mutation=None):
    """C and the two registers this function leaves behind, with one defect bent."""
    panel = (RECORD_VALUE if mutation == "centred_from_the_wrong_global" else PANEL_VALUE)
    offset = OFFSET_VALUE if mutation != "no_subtraction" else 0
    centre = mask(panel - offset)

    record = RECORD_VALUE if mutation != "record_from_the_wrong_global" else OTHER_WORD
    measure = MEASURE_VALUE if mutation != "measure_ignored" else 0
    row_offset = 0x62 if mutation == "row_offset_wrong" else ROW_OFFSET   # the inline copy's offset
    centre_left = 0x30 if mutation == "centre_offset_wrong" else CENTRE_OFFSET
    return {"centre": centre,
            "ecx": mask(centre - centre_left),
            "edx": mask(record + measure + case.word - row_offset)}


def model(case, got, mutation=None):
    """What it does: one call to the centring routine with C, the pass-through and 0 on the stack,
    ECX 0x5a left of C and EDX that sum less 0x1e0; EBP comes back and EAX is the routine's answer."""
    values = computations(case, mutation)
    first, second, third = values["centre"], case.pass_through, 0
    if mutation == "words_swapped":                     # one that passes them the other way round
        first, second = second, first
    elif mutation == "third_word_is_one":               # and one that does not pass nothing
        third = 1
    elif mutation == "pass_through_not_passed":
        second = 0

    return {
        "calls": (("centre", values["ecx"], values["edx"], first, second, third),),
        "eax": CENTRE_ANSWER if mutation != "answer_clobbered" else 0,
        "ecx": values["ecx"],
        "edx": values["edx"],
        "ebx": INCOMING_EBX,
        "esi": INCOMING_ESI,
        "edi": INCOMING_EDI,
        "ebp": 0x5A5ABEEF if mutation != "ebp_not_restored" else values["centre"],
        "esp": ENTRY_SP + (4 if mutation == "stack_imbalanced" else 0),
        "eip": emu.RET_MAGIC,
    }


MUTATIONS = (
    "centred_from_the_wrong_global", "no_subtraction", "centre_offset_wrong", "row_offset_wrong",
    "words_swapped", "third_word_is_one", "pass_through_not_passed", "measure_ignored",
    "record_from_the_wrong_global", "answer_clobbered", "ebp_not_restored", "stack_imbalanced",
)

KEYS = ("calls", "eax", "ecx", "edx", "ebx", "esi", "edi", "ebp", "esp", "eip")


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


def fixed_cases():
    """The y values those call sites push, the ones around them and strings of several shapes."""
    return (
        Case(0x1092, 0x9C),                     # what FUN_004aace0 pushes at 0x4ab0a9
        Case(0x1087, 0xA8),
        Case(0x1093, 0x102),
        Case(0x1094, 0x10E),
        Case(0x1087, 0x11A),
        Case(0x1095, 0x178),
        Case(0, 0),                             # no pass-through and nothing on the stack
        Case(MASK32, MASK32),                   # both read as negative
    )


def random_case(rng):
    return Case(pass_through=rng.choice((0, 1, 0x1092, rng.getrandbits(32))),
                word=rng.choice((0, 0x9C, MASK32, rng.getrandbits(32))))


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
    print(f"ok: {max(args.count, len(fixed_cases()))} cases for FUN_{FUNC:08x} skilltree_text_centred")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()
