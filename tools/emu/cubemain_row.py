# SPDX-License-Identifier: GPL-3.0-or-later
r"""A cubemain row by index, on game.exe 1.14d, against a model of it.

    cd tools/emu && .venv/bin/python cubemain_row.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_0066a1b0

FUN_0066a1b0 (`0x66a1b0..0x66a1f7`, 74 bytes, one stack word, `RET 4`)
is called once, from `FUN_005665f0` at `0x566644`:

- The cubemain base is the dword at `0x96d628`; a null base takes the
  fatal error path, line `0x34e`.
- The row count is the dword at `0x96d62c`. A signed index below it
  returns `base + index * 0x148` (a negative index passes the `JL`);
  an index at or above it takes the fatal path, line `0x34f`.

## The oracle

`FUN_0066a1b0` runs as game.exe wrote it. Only the fatal path is
hooked: `FUN_00408090` records the line it is handed and
`FUN_00408a60` raises, so the oracle sees the line instead of the
process exiting. Fixed cases cover a null base, a zero count, a
negative index, the last row and the first row past the count;
random cases re-roll the base, the count and the index.
`--mutation-check` plants defects in the model: `null_base_accepted`,
`bound_inclusive`, `bound_unsigned`, `stride_wrong` and
`count_off_by_one`.

No MPQs are read. `drops.py` calls `FUN_0066a1b0` for real inside the
cube flow; this oracle runs it on its own.
"""
import argparse
import random
from pathlib import Path

import checked_emu
import emu

FUNC = 0x66A1B0                  # the cubemain row by index
GET_IP = 0x408090                # the fatal path's first call (line in arg 0)
ERR_HALT = 0x408A60              # the fatal path's halt
BASE = 0x96D628                  # the cubemain table base
COUNT = 0x96D62C                 # the row count (signed)
STRIDE = 0x148


class Halt(Exception):
    """The fatal error path, with the source line it was given."""

    def __init__(self, line):
        super().__init__(line)
        self.line = line


def _u32(value):
    return value & 0xFFFFFFFF


def _s32(value):
    return value - 0x100000000 if value & 0x80000000 else value


def expected(case, mutation=None):
    """("halt", line) or ("row", address)."""
    if case["base"] == 0 and mutation != "null_base_accepted":
        return ("halt", 0x34E)
    if mutation == "bound_unsigned":
        in_range = _u32(case["index"]) < _u32(case["count"])
    elif mutation == "bound_inclusive":
        in_range = _s32(case["index"]) < _s32(case["count"]) or case["index"] == case["count"]
    elif mutation == "count_off_by_one":
        in_range = _s32(case["index"]) < _s32(case["count"]) + 1
    else:
        in_range = _s32(case["index"]) < _s32(case["count"])
    if not in_range:
        return ("halt", 0x34F)
    stride = 0x140 if mutation == "stride_wrong" else STRIDE
    return ("row", _u32(case["base"] + case["index"] * stride))


class Rig:
    """Runs FUN_0066a1b0 on game.exe with only the fatal path hooked."""

    def __init__(self, exe=None):
        self.machine = checked_emu.CheckedEmu(str(exe) if exe else None)
        self.machine.hook(GET_IP, self.on_get_ip, 1)
        self.machine.hook(ERR_HALT, self.on_halt, 3)

    def on_get_ip(self, current):
        self.line = current.arg(0)
        return 0x1234

    def on_halt(self, current):
        raise Halt(getattr(self, "line", None))


def fixed_cases():
    """Null base, zero count, negative index, last row and first past it."""
    return [
        {"base": 0, "count": 96, "index": 0},            # null base: fatal 0x34e
        {"base": 0x100000, "count": 0, "index": 0},      # zero count: fatal 0x34f
        {"base": 0x100000, "count": 96, "index": -1},    # negative index: passes JL
        {"base": 0x100000, "count": 96, "index": 95},    # last row
        {"base": 0x100000, "count": 96, "index": 96},    # first past the count
        {"base": 0x200000, "count": 1, "index": 0},      # single row
    ]


def random_case(rng):
    return {"base": rng.choice((0, 0x100000, 0x200000, rng.randrange(1, 0x400000))),
            "count": rng.choice((0, 1, 96, 200, rng.randrange(-2, 300))),
            "index": rng.choice((-3, -1, 0, 1, 95, 96, 199, 200, rng.randrange(-5, 260)))}


def compare(rig, seed, count, mutation=None):
    """Runs the fixed and the random cases; returns the first difference or None."""
    rng = random.Random(seed)
    fixed = fixed_cases()
    for number in range(max(count, len(fixed))):
        one = fixed[number] if number < len(fixed) else random_case(rng)
        rig.machine.w32(BASE, _u32(one["base"]))
        rig.machine.w32(COUNT, _u32(one["count"]))
        try:
            got = ("row", _u32(rig.machine.call(FUNC, _u32(one["index"]))))
        except Halt as halt:
            got = ("halt", halt.line)
        want = expected(one, mutation)
        if got != want:
            return f"case {number}: {one} gives {got}, the model says {want}"
    return None


MUTATIONS = [
    "null_base_accepted",  # a null base returns index * stride instead of halting
    "bound_inclusive",     # index == count is a row, not a halt
    "bound_unsigned",      # the JL bound compares unsigned
    "stride_wrong",        # rows are 0x140 bytes, not 0x148
    "count_off_by_one",    # one row past the count is still a row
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
    print(f"ok: {total} FUN_{FUNC:08x} cubemain row cases, 0 differences")
    if args.mutation_check:
        for name in MUTATIONS:
            caught = compare(rig, args.seed, args.count, name)
            if not caught:
                raise SystemExit(f"FAIL mutation {name} was not caught")
            print(f"caught {name}: {caught[:140]}")


if __name__ == "__main__":
    main()
