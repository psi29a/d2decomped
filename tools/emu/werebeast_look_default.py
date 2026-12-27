#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_005c6bf0 (werebeast_look_default) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python werebeast_look_default.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 005c6bf0

FUN_005c6bf0 takes ECX as the unit and EDX as the mode default (86 bytes,
0x5c6bf0..0x5c6c45). Its body builds three cells and calls the disguise look
FUN_00645270 with them, then answers with the mode cell:

1. A unit whose first dword is 0 (a player) returns EDX untouched: no call.
2. Any other unit (including none at all) calls FUN_00645270(unit, &type,
   &class, &mode, ".\\SKILLS\\SkillDruid.cpp", 0x9c). The type cell starts
   at [unit] (6 when there is no unit), the class cell at [unit + 4] (-1
   with none); mode starts at EDX.
3. What FUN_00645270 leaves in the mode cell is the function's answer; a
   native call that changes nothing returns EDX (frontier-ring.md
   `werebeast_state_end` calls it from FUN_005c6c50).

## The oracle

Each case plants a unit block and a seed for what the look writes, hooks
FUN_00645270 to record the six arguments (the cells' starting values read
back from memory) and then runs the wrapper; the observations are EAX and
the recorded calls. Mutants `null_type_default_zero`,
`null_class_default_zero`, `player_calls_look`, `type_from_unit_plus_four`,
`line_arg_off_by_one` and `swapped_out_cells` plant model faults; each is
caught at the default count and at `--count 1`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EIP, UC_X86_REG_ESP

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x5C6BF0
NAME = "werebeast_look_default"
LOOK = 0x645270               # the disguise look, stdcall with six arguments
FILE_ARG = 0x6E30AC           # ".\\SKILLS\\SkillDruid.cpp", pushed verbatim
LINE_ARG = 0x9C               # its line number, pushed verbatim
NULL_TYPE_DEFAULT = 6         # the type cell's start with no unit at all
PLAYER_TYPE = 0               # [unit] == 0 skips the call and answers EDX
UNIT_WORDS = 0x40             # a planted unit block; only +0 and +4 are read
LIMIT = 20000
STOCK = ("55" "8b ec" "83 ec 0c" "85 c9" "8b c2" "56" "89 45 fc" "74 0b"
         "8b 31" "85 f6" "75 0a" "5e" "8b e5" "5d" "c3" "be 06 00 00 00"
         "85 c9" "89 75 f4" "75 05" "83 c8 ff" "eb 03" "8b 41 04"
         "68 9c 00 00 00" "68 ac 30 6e 00" "89 45 f8" "8d 45 fc" "50"
         "8d 55 f8" "52" "8d 45 f4" "50" "51" "e8 32 e6 07 00" "8b 45 fc"
         "5e" "8b e5" "5d" "c3")


def stock_bytes(machine):
    """The body the model rebuilds, so a patched exe claims nothing."""
    want = bytes.fromhex(STOCK.replace(" ", ""))
    got = bytes(machine.read(ADDR, len(want)))
    if got != want:
        raise SystemExit(f"FUN_{ADDR:08x} does not carry the {len(want)} body this oracle "
                         f"reads: {got.hex()}")


class Rig:
    """One emulator; each case plants its unit and seeds what the look answers."""

    def __init__(self, exe):
        self.machine = machine = emu.Emu(exe)
        stock_bytes(machine)
        self.unit = machine.alloc(UNIT_WORDS)
        self.calls = []
        self.seed = [0, 0, 0]

        def on_look(e):
            self.calls.append((e.arg(0),
                               machine.r32(e.arg(1)), machine.r32(e.arg(2)), machine.r32(e.arg(3)),
                               e.arg(4), e.arg(5)))
            machine.w32(e.arg(1), self.seed[0] & 0xFFFFFFFF)
            machine.w32(e.arg(2), self.seed[1] & 0xFFFFFFFF)
            machine.w32(e.arg(3), self.seed[2] & 0xFFFFFFFF)
            return 0

        machine.hook(LOOK, on_look, 6)

    def run(self, case):
        (is_null, type_val, class_val, mode_in, fake_type, fake_class, fake_mode) = case
        machine = self.machine
        self.calls = []
        self.seed = [fake_type, fake_class, fake_mode]
        if not is_null:
            machine.w32(self.unit, type_val & 0xFFFFFFFF)
            machine.w32(self.unit + 4, class_val & 0xFFFFFFFF)
        result = machine.call(ADDR, ecx=(0 if is_null else self.unit), edx=mode_in, limit=LIMIT)
        return {"eax": result & 0xFFFFFFFF,
                "eip": machine.mu.reg_read(UC_X86_REG_EIP),
                "esp": machine.mu.reg_read(UC_X86_REG_ESP),
                "calls": tuple(self.calls)}


def model(rig, case, mutation=None):
    """What FUN_005c6bf0 should answer: the look's mode cell, or EDX untouched."""
    (is_null, type_val, class_val, mode_in, fake_type, fake_class, fake_mode) = case
    dispatched = is_null or type_val != PLAYER_TYPE
    if mutation == "player_calls_look":
        dispatched = True
    calls = ()
    result = mode_in & 0xFFFFFFFF
    if dispatched:
        if is_null:
            type_in = 0 if mutation == "null_type_default_zero" else NULL_TYPE_DEFAULT
            class_in = 0 if mutation == "null_class_default_zero" else 0xFFFFFFFF
        else:
            type_in = class_val if mutation == "type_from_unit_plus_four" else type_val & 0xFFFFFFFF
            class_in = class_val & 0xFFFFFFFF
        line = LINE_ARG - 1 if mutation == "line_arg_off_by_one" else LINE_ARG
        mode_word = mode_in & 0xFFFFFFFF
        calls = ((0 if is_null else rig.unit, class_in, type_in, mode_word, FILE_ARG, line),) \
            if mutation == "swapped_out_cells" else \
            ((0 if is_null else rig.unit, type_in, class_in, mode_word, FILE_ARG, line),)
        result = fake_mode & 0xFFFFFFFF
    return {"eax": result & 0xFFFFFFFF, "eip": emu.RET_MAGIC,
            "esp": emu.STACK + emu.STACK_SIZE - 0x1000, "calls": calls}


def fixed_cases():
    """(no unit?, [unit], [unit+4], EDX, the look's three answers)."""
    return [
        (True, 0, 0, 0x3C, 101, 202, 303),                    # no unit: calls with 6 and -1
        (False, 1, 5, 0x2A, -4, 9, 77),                       # a monster: [unit] and [unit+4]
        (False, 0, 5, 0x7F00D, -9, -9, -9),                   # a player: no call, EDX back
        (False, 2, 0, 1, 4, 5, 6),                            # any non-zero first dword calls
        (True, 9, 9, 7, -1, -2, -3),                          # a second no-unit case
        (False, 3, -1, -8, 11, 12, 13),                       # negative class into the call
    ]


def random_case(rng):
    is_null = rng.random() < 0.4
    return (is_null, rng.choice((0, 1, 2, 3, rng.getrandbits(8))),
            rng.choice((-1, 0, 1, 5, rng.getrandbits(32) - 2 ** 31)),
            rng.choice((0, 1, -1, rng.getrandbits(32))),
            rng.choice((0, 7, -1, rng.getrandbits(32) - 2 ** 31)),
            rng.choice((0, 8, -2, rng.getrandbits(32) - 2 ** 31)),
            rng.choice((1, 9, 0, rng.getrandbits(32))))


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first difference."""
    rng = random.Random(seed)
    cases = fixed_cases()
    cases.extend(random_case(rng) for _ in range(max(0, count - len(cases))))
    rig.cases_run = len(cases)
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model(rig, case, mutation)
        for key in ("eax", "eip", "esp", "calls"):
            if got[key] != want[key]:
                return (f"case {number} FUN_{ADDR:08x} inputs={case!r} {key}: "
                        f"got={got[key]!r} want={want[key]!r}")
    return None


MUTATIONS = ("null_type_default_zero", "null_class_default_zero", "player_calls_look",
             "type_from_unit_plus_four", "line_arg_off_by_one", "swapped_out_cells")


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
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    rig = Rig(str(exe))
    difference = check(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {rig.cases_run} cases for FUN_{ADDR:08x} {NAME}")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{ADDR:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()