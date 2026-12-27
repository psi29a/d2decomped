# SPDX-License-Identifier: GPL-3.0-or-later
r"""A class's first MonEquip row, on game.exe 1.14d, against a model of it.

    cd tools/emu && .venv/bin/python mon_equip_first.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_005d30a0

FUN_005d30a0 (`0x5d30a0..0x5d30e3`, 68 bytes, fastcall ECX a MonStats
index, plain `RET`) is called once, from `FUN_005d6b60` at `0x5d6b8d`:

- A negative index, or one at or above the count at
  `[[0x744304] + 0xa80]`, gives 0.
- The MonStats row at `[[0x744304] + 0xa78] + index * 0x1a8` gives 0 when
  the row pointer is 0; otherwise the signed word at `row + 0x2a` is the
  first MonEquip row, and a negative word gives 0.
- The answer is `[[0x744304] + 0xbe0] + first * 0x1c` (MonEquip rows are
  0x1c bytes).

## The oracle

The function runs as game.exe wrote it; it touches no callee, so nothing
is hooked. The data-tables pointer at `0x744304`, its count and table
bases, and the MonStats rows come from the case. Fixed cases cover the
negative and upper bounds, a null row, a negative first index, and first
indices 0, 1 and 0x7fff; random cases re-roll all of it.
`--mutation-check` plants defects in the model: `bound_inclusive`,
`negative_index_accepted`, `null_row_accepted` and `index_as_byte`.

No MPQs are read. `mon_equip.py` and `unit_seed_init.py` only mentioned
`FUN_005d30a0`; this oracle runs it for real.
"""
import argparse
import random
from pathlib import Path

import checked_emu
import emu

FUNC = 0x5D30A0                  # the first MonEquip row of a class
TABLES_PTR = 0x744304            # pointer to the data tables
MONSTATS_BASE = 0xA78            # MonStats rows, stride 0x1a8
MONSTATS_COUNT = 0xA80           # the MonStats count (signed)
MONEQUIP_BASE = 0xBE0            # MonEquip rows, stride 0x1c
FIRST_OFF = 0x2A                 # the first MonEquip row, a signed word
MONSTATS_STRIDE = 0x1A8
MONEQUIP_STRIDE = 0x1C


def _u32(value):
    return value & 0xFFFFFFFF


def _s16(value):
    return value - 0x10000 if value & 0x8000 else value


def expected(case, mutation=None):
    """The MonEquip row pointer, or 0."""
    index, count = case["index"], case["count"]
    if index < 0 or (index == count and mutation != "bound_inclusive") or index > count:
        return 0
    row_addr = _u32(case["monstats_base"] + index * MONSTATS_STRIDE)
    if row_addr == 0 and mutation != "null_row_accepted":
        return 0
    row = case["rows"][index] if index < len(case["rows"]) else 0
    first = _s16(row)
    if mutation == "index_as_byte":
        first = row & 0xFF
    if first < 0 and mutation != "negative_index_accepted":
        return 0
    return case["monequip_base"] + first * MONEQUIP_STRIDE


class Rig:
    """One emulated game.exe with data-tables blocks for FUN_005d30a0."""

    def __init__(self, exe=None):
        self.machine = checked_emu.CheckedEmu(str(exe) if exe else None)
        self.tables = self.machine.alloc(0xC00)
        self.monstats = self.machine.alloc(0x4000)
        self.monequip = self.machine.alloc(0x1000)
        self.machine.w32(TABLES_PTR, self.tables)
        self.machine.w32(self.tables + MONEQUIP_BASE, self.monequip)


def compare(rig, seed, count, mutation=None):
    """Runs the fixed and the random cases; returns the first difference or None."""
    rng = random.Random(seed)
    fixed = fixed_cases(rig)
    for number in range(max(count, len(fixed))):
        one = fixed[number] if number < len(fixed) else random_case(rig, rng)
        machine = rig.machine
        machine.w32(rig.tables + MONSTATS_COUNT, _u32(one["count"]))
        machine.w32(rig.tables + MONSTATS_BASE, one["monstats_base"])
        for slot, word in enumerate(one["rows"]):
            machine.w32(rig.monstats + slot * MONSTATS_STRIDE + FIRST_OFF, word)
        got = machine.call(FUNC, ecx=_u32(one["index"]))
        want = expected(one, mutation)
        if got != want:
            return (f"case {number}: index {one['index']} with count {one['count']} and rows "
                    f"{[hex(w) for w in one['rows']]} gives {got:#x}, the model says {want:#x}")
    return None


def fixed_cases(rig):
    """The bounds, a null row, and first indices 0, 1, -1 and 0x7fff."""
    return [
        {"index": 0, "count": 4, "rows": [3, 0, 0, 0], "monstats_base": rig.monstats, "monequip_base": rig.monequip},
        {"index": 1, "count": 4, "rows": [3, 0, 0, 0], "monstats_base": rig.monstats, "monequip_base": rig.monequip},
        {"index": -1, "count": 4, "rows": [3, 0, 0, 0], "monstats_base": rig.monstats, "monequip_base": rig.monequip},
        {"index": 4, "count": 4, "rows": [3, 0, 0, 0], "monstats_base": rig.monstats, "monequip_base": rig.monequip},
        {"index": 5, "count": 4, "rows": [3, 0, 0, 0], "monstats_base": rig.monstats, "monequip_base": rig.monequip},
        {"index": 0, "count": 4, "rows": [0xFFFF, 0, 0, 0], "monstats_base": rig.monstats, "monequip_base": rig.monequip},
        {"index": 0, "count": 4, "rows": [0x7FFF, 0, 0, 0], "monstats_base": rig.monstats, "monequip_base": rig.monequip},
        {"index": 0, "count": 4, "rows": [3, 0, 0, 0], "monstats_base": 0, "monequip_base": rig.monequip},
        {"index": 0, "count": 0, "rows": [], "monstats_base": rig.monstats, "monequip_base": rig.monequip},
    ]


def random_case(rig, rng):
    count = rng.choice((0, 1, 3, 4, 8, rng.randrange(0, 10)))
    rows = [rng.choice((0, 1, 2, 3, 5, 0x100, 0x7FFF, 0x8000, 0xFFFF, rng.randrange(0x10000)))
            for _ in range(max(1, count))]
    base = 0 if rng.random() < 0.1 else rig.monstats
    index = rng.choice((count - 1, count, count + 1, -1, 0, 1, 2, rng.randrange(-1, max(2, count + 2))))
    if base == 0 and index != 0:
        index = 0            # only row 0 is null when the base is 0; others read low memory
    return {"index": index, "count": count, "rows": rows,
            "monstats_base": base, "monequip_base": rig.monequip}


MUTATIONS = [
    "bound_inclusive",         # the index at the count is accepted
    "negative_index_accepted",  # a -1 first index is read as 0xffff
    "null_row_accepted",       # a null MonStats base still answers a row
    "index_as_byte",           # the low byte of the word, not the signed word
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
    total = max(args.count, len(fixed_cases(rig)))
    print(f"ok: {total} FUN_{FUNC:08x} first MonEquip row cases, 0 differences")
    if args.mutation_check:
        for name in MUTATIONS:
            caught = compare(rig, args.seed, args.count, name)
            if not caught:
                raise SystemExit(f"FAIL mutation {name} was not caught")
            print(f"caught {name}: {caught[:140]}")


if __name__ == "__main__":
    main()
