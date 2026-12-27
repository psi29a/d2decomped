# SPDX-License-Identifier: GPL-3.0-or-later
r"""Making an object's 8-byte header pair, on game.exe 1.14d.

    cd tools/emu && .venv/bin/python object_header_pair.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_0054f520

FUN_0054f520 (`0x54f520..0x54f573`, 84 bytes, fastcall ECX an owner
record, plain `RET`) is called once, from `FUN_0054f5d0` at
`0x54f74b`:

- Two 8-byte blocks come from `alloc_checked` (`FUN_0040b430`) out
  of the pool at `ECX + 0x1c`, asserted at `".\OBJECTS\Objects.cpp"`
  (`0x6e10c8`) line `0x1b8` for the first and `0x1bc` for the second.
- The first block gets `0` and `-1`; the second gets `-1` and `0`;
  then the first block's `+0` is overwritten with the second block.
  The first block is returned.

## The oracle

`FUN_0054f520` runs as game.exe wrote it; only `alloc_checked` (ECX
pool, EDX size, three stack words) is hooked, returning two scripted
blocks in call order and logging each call. After the run the return
value and both blocks are read back. Fixed cases cover two distinct
pools; random cases re-roll the pool. `--mutation-check` plants
defects in the model: `lines_swapped`, `first_fields_swapped`,
`link_wrong`, `second_size_wrong` and `pool_from_ecx`.

No MPQs are read.
"""
import argparse
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

import checked_emu
import emu

FUNC = 0x54F520                  # the object header pair
ALLOC = 0x40B430                 # alloc_checked (ECX pool, EDX size, 3 stack words)
FILE_ADDR = 0x6E10C8             # ".\OBJECTS\Objects.cpp"


def expected(case, mutation=None):
    """(alloc calls, return value, first block, second block) the model predicts."""
    first_line, second_line = (0x1BC, 0x1B8) if mutation == "lines_swapped" else (0x1B8, 0x1BC)
    pool = case["owner"] if mutation == "pool_from_ecx" else case["pool"]
    second_size = 4 if mutation == "second_size_wrong" else 8
    calls = [("alloc", pool, 8, FILE_ADDR, first_line, 0),
             ("alloc", pool, second_size, FILE_ADDR, second_line, 0)]
    if mutation == "first_fields_swapped":
        first = (0xFFFFFFFF, 0)
    else:
        first = (case["second"], 0xFFFFFFFF)
    if mutation == "link_wrong":
        first = (0, 0xFFFFFFFF)
    return calls, case["first"], first, (0xFFFFFFFF, 0)


class Rig:
    """One emulated game.exe with alloc_checked hooked."""

    def __init__(self, exe=None):
        self.machine = checked_emu.CheckedEmu(str(exe) if exe else None)
        self.owner = self.machine.alloc(0x100)
        self.pool = self.machine.alloc(0x1000)
        self.first = self.machine.alloc(0x10)
        self.second = self.machine.alloc(0x10)
        self.machine.w32(self.owner + 0x1C, self.pool)
        self.calls = []

        def alloc(current):
            self.calls.append(("alloc", current.mu.reg_read(UC_X86_REG_ECX),
                               current.mu.reg_read(UC_X86_REG_EDX),
                               current.arg(0), current.arg(1), current.arg(2)))
            return self.first if len(self.calls) == 1 else self.second

        self.machine.hook(ALLOC, alloc, 3)


def fixed_cases():
    """Two pools, and a pool value past one byte."""
    return [
        {"owner": 0x5000, "pool": 0x6000},
        {"owner": 0x7000, "pool": 0x12345678},
    ]


def random_case(rng):
    return {"owner": rng.randrange(1, 0x10000), "pool": rng.getrandbits(32)}


def compare(rig, seed, count, mutation=None):
    """Runs the fixed and the random cases; returns the first difference or None."""
    rng = random.Random(seed)
    fixed = fixed_cases()
    for number in range(max(count, len(fixed))):
        one = fixed[number] if number < len(fixed) else random_case(rng)
        machine = rig.machine
        machine.w32(rig.owner + 0x1C, one["pool"])
        for block in (rig.first, rig.second):
            machine.mu.mem_write(block, b"\xee" * 0x10)
        rig.calls.clear()
        got = machine.call(FUNC, ecx=rig.owner)
        first = (machine.r32(rig.first), machine.r32(rig.first + 4))
        second = (machine.r32(rig.second), machine.r32(rig.second + 4))
        want = expected(dict(one, first=rig.first, second=rig.second), mutation)
        if (rig.calls, got, first, second) != want:
            return (f"case {number}: {one} gives ({rig.calls}, {got:#x}, {first}, {second}), "
                    f"the model says {want}")
    return None


MUTATIONS = [
    "lines_swapped",      # the first block cites line 0x1bc, the second 0x1b8
    "first_fields_swapped",  # the first block is (-1, 0), not (second, -1)
    "link_wrong",         # the first block's +0 stays 0
    "second_size_wrong",  # the second block is 4 bytes, not 8
    "pool_from_ecx",      # the pool is ECX itself, not ECX + 0x1c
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
    print(f"ok: {total} FUN_{FUNC:08x} object header pair cases, 0 differences")
    if args.mutation_check:
        for name in MUTATIONS:
            caught = compare(rig, args.seed, args.count, name)
            if not caught:
                raise SystemExit(f"FAIL mutation {name} was not caught")
            print(f"caught {name}: {caught[:140]}")


if __name__ == "__main__":
    main()
