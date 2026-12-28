# SPDX-License-Identifier: GPL-3.0-or-later
r"""Clearing a pet's colour when its roster state is 2, on game.exe 1.14d.

    cd tools/emu && .venv/bin/python pet_colour_gate.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_00462ca0

FUN_00462ca0 (`0x462ca0..0x462cf1`, 83 bytes, hidden EBX, plain `RET`)
is called once, from `FUN_00462d00` at `0x462ea3`:

- `FUN_00462930` runs first with ECX the hidden EBX value.
- `FUN_00478f20` is then called with ECX `[EBX + 4]`, EDX `7` and a
  stack word `0`; a `-1` answer returns `0` at once.
- `FUN_00463990` with ECX that answer and EDX `1` must answer
  non-zero, and `FUN_00478e40` with ECX that answer must give a
  record whose dword at `+8` is `2`.
- Only then is `FUN_00467410` (`pet_colour_set`) called, with ECX
  `[EBX + 4]`, EDX the `FUN_00463990` answer and a stack word `0`.
  The function always returns `0`.

## The oracle

`FUN_00462ca0` runs as game.exe wrote it. All five callees are hooked
and logged with their ECX, EDX and stack words, and each returns a
scripted value. Fixed cases cover the `-1` answer, a zero
`FUN_00463990` answer, and a colour record of `2` and of another value;
random cases re-roll all of it. `--mutation-check` plants defects in
the model: `minus_one_gate_dropped`, `client_gate_dropped`,
`colour_value_wrong` and `colour_set_args_swapped`.

No MPQs are read.
"""
import argparse
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

import checked_emu
import emu

FUNC = 0x462CA0                  # the pet colour gate
FIRST = 0x462930                 # runs first, ECX the hidden EBX
PET_FIND = 0x478F20              # ECX [EBX + 4], EDX 7, one stack word
CLIENT_FIND = 0x463990           # ECX pet find, EDX 1
PET_DATA = 0x478E40              # ECX pet find -> colour record
COLOUR_SET = 0x467410            # ECX [EBX + 4], EDX client find, one stack word


def _u32(value):
    return value & 0xFFFFFFFF


def expected(case, mutation=None):
    """The hook log the model predicts (the function always returns 0)."""
    log = [("first", case["self"], None, ())]
    log.append(("pet_find", case["owner"], 7, (0,)))
    if case["pet_find"] == -1 and mutation != "minus_one_gate_dropped":
        return log
    log.append(("client_find", case["pet_find"], 1, ()))
    if case["client_find"] == 0 and mutation != "client_gate_dropped":
        return log
    log.append(("pet_data", case["pet_find"], None, ()))
    colour = 3 if mutation == "colour_value_wrong" else case["colour"]
    if colour == 2:
        if mutation == "colour_set_args_swapped":
            log.append(("colour_set", case["pet_find"], case["owner"], (0,)))
        else:
            log.append(("colour_set", case["owner"], case["client_find"], (0,)))
    return log


class Rig:
    """One emulated game.exe with the five callees hooked."""

    def __init__(self, exe=None):
        self.machine = checked_emu.CheckedEmu(str(exe) if exe else None)
        self.self_ptr = self.machine.alloc(0x100)
        self.owner = self.machine.alloc(0x100)
        self.pet_data_block = self.machine.alloc(0x100)
        self.machine.w32(self.self_ptr + 4, self.owner)
        self.events = []
        self.pet_find_result = 0xFFFFFFFF
        self.client_find_result = 0

        def first(current):
            self.events.append(("first", _u32(current.mu.reg_read(UC_X86_REG_ECX)), None, ()))
            return 0

        def pet_find(current):
            self.events.append(("pet_find", _u32(current.mu.reg_read(UC_X86_REG_ECX)),
                                _u32(current.mu.reg_read(UC_X86_REG_EDX)),
                                (current.arg(0),)))
            return self.pet_find_result

        def client_find(current):
            self.events.append(("client_find", _u32(current.mu.reg_read(UC_X86_REG_ECX)),
                                _u32(current.mu.reg_read(UC_X86_REG_EDX)), ()))
            return self.client_find_result

        def pet_data(current):
            self.events.append(("pet_data", _u32(current.mu.reg_read(UC_X86_REG_ECX)), None, ()))
            return self.pet_data_block

        def colour_set(current):
            self.events.append(("colour_set", _u32(current.mu.reg_read(UC_X86_REG_ECX)),
                                _u32(current.mu.reg_read(UC_X86_REG_EDX)),
                                (current.arg(0),)))
            return 0

        self.machine.hook(FIRST, first, 0)
        self.machine.hook(PET_FIND, pet_find, 1)
        self.machine.hook(CLIENT_FIND, client_find, 0)
        self.machine.hook(PET_DATA, pet_data, 0)
        self.machine.hook(COLOUR_SET, colour_set, 1)


def fixed_cases():
    """-1, zero client, colour 2, colour 3 and a null colour record."""
    return [
        {"pet_find": -1, "client_find": 0x3000, "colour": 2},
        {"pet_find": 0x2000, "client_find": 0, "colour": 2},
        {"pet_find": 0x2000, "client_find": 0x3000, "colour": 2},
        {"pet_find": 0x2000, "client_find": 0x3000, "colour": 3},
        {"pet_find": 0x2000, "client_find": 0x3000, "colour": 0},
    ]


def random_case(rng):
    return {"pet_find": rng.choice((-1, 0x2000, 0x5000, rng.randrange(0, 0x10000))),
            "client_find": rng.choice((0, 0x3000, 0x6000, rng.randrange(0, 0x10000))),
            "colour": rng.choice((0, 1, 2, 2, 3, rng.randrange(0, 6)))}


def compare(rig, seed, count, mutation=None):
    """Runs the fixed and the random cases; returns the first difference or None."""
    rng = random.Random(seed)
    fixed = fixed_cases()
    for number in range(max(count, len(fixed))):
        one = fixed[number] if number < len(fixed) else random_case(rng)
        machine = rig.machine
        machine.w32(rig.self_ptr + 4, rig.owner)
        rig.pet_find_result = _u32(one["pet_find"]) if one["pet_find"] != -1 else 0xFFFFFFFF
        rig.client_find_result = _u32(one["client_find"])
        machine.w32(rig.pet_data_block + 8, _u32(one["colour"]))
        rig.events.clear()
        got = _u32(machine.call(FUNC, regs={"ebx": rig.self_ptr}))
        want = expected(dict(one, self=rig.self_ptr, owner=rig.owner), mutation)
        if rig.events != want or got != 0:
            return (f"case {number}: {one} gives ({rig.events}, {got:#x}), "
                    f"the model says ({want}, 0x0)")
    return None


MUTATIONS = [
    "minus_one_gate_dropped",     # a -1 pet find still walks the chain
    "client_gate_dropped",        # a zero client find still reads the record
    "colour_value_wrong",         # a colour of 2 is treated as 3
    "colour_set_args_swapped",    # the colour set gets (pet_find, owner)
]


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d (default: bin/game.exe in the data folder emu.py finds)")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=200)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()

    exe = args.exe or Path(emu.data_path()) / "bin" / "game.exe"
    rig = Rig(exe)
    difference = compare(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    total = max(args.count, len(fixed_cases()))
    print(f"ok: {total} FUN_{FUNC:08x} pet colour gate cases, 0 differences")
    if args.mutation_check:
        for name in MUTATIONS:
            caught = compare(rig, args.seed, args.count, name)
            if not caught:
                raise SystemExit(f"FAIL mutation {name} was not caught")
            print(f"caught {name}: {caught[:140]}")


if __name__ == "__main__":
    main()
