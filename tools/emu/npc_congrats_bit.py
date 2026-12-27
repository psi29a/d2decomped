# SPDX-License-Identifier: GPL-3.0-or-later
r"""An NPC class's congratulations bit, on game.exe 1.14d, against a model of it.

    cd tools/emu && .venv/bin/python npc_congrats_bit.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_00572470 FUN_00410b30

FUN_00572470 (`0x572470..0x5724bf`, 69 bytes, fastcall ECX a player-data
record, EDX a MonStats class, plain `RET`) is called once, from
`FUN_00545090` at `0x5450c9`, which tests the answer against zero:

- The table at `0x732738` holds `{class, bit}` rows of 8 bytes, counted
  by the signed dword at `0x732734`. The first row whose class equals EDX
  gives the bit; no match (or a count at or below zero) gives bit 0.
- The answer is `FUN_00410b30([*[ECX + 4]], bit)`: the byte at
  `bitfield + (bit >> 3)` masked by the `0x6ce268` table entry `bit & 7`
  (the player's second bitfield, reached through the record's `+4`
  pointer).

## The oracle

Both functions run as game.exe wrote them; neither touches another
callee, so nothing is hooked. The class/bit table, the count, the player
record and its bitfield come from the case, and the mask table is checked
once against `1 << i`. Fixed cases cover a first and a last match, a
duplicate class, an absent class, a zero and a negative count, and bits
in the first and second bitfield bytes; random cases re-roll all of it.
`--mutation-check` plants defects in the model: `last_match`,
`absent_bit_one`, `count_guard_dropped` and `bit_from_class`.

No MPQs are read. `quest_packets.py` only hooked `FUN_00572470`; this
oracle runs it and `FUN_00410b30` for real.
"""
import argparse
import random
from pathlib import Path

import checked_emu
import emu

FUNC = 0x572470                  # the congratulations bit test
BIT_TEST = 0x410B30              # byte[ptr + bit >> 3] & mask[bit & 7]
TABLE = 0x732738                 # {class, bit} rows, 8 bytes each
TABLE_COUNT = 0x732734           # the row count (signed)
MASK_TABLE = 0x6CE268            # entry i = 1 << i


def _u32(value):
    return value & 0xFFFFFFFF


def _s32(value):
    return value - 0x100000000 if value & 0x80000000 else value


def expected(case, mutation=None):
    """The masked bitfield byte, or 0 when the bit is clear."""
    rows, count = case["rows"], case["count"]
    bit = 0
    # A dropped count bound scans every written row, past the signed count.
    scan = rows if mutation == "count_guard_dropped" else rows[:max(0, count)]
    if _s32(count) > 0 or mutation == "count_guard_dropped":
        found = [row for row in scan if row[0] == case["class"]]
        if found:
            row = found[-1] if mutation == "last_match" else found[0]
            bit = row[0] if mutation == "bit_from_class" else row[1]
        elif mutation == "absent_bit_one":
            bit = 1
    byte = case["bitfield"][bit >> 3] if 0 <= (bit >> 3) < len(case["bitfield"]) else 0
    return byte & (1 << (bit & 7))


class Rig:
    """One emulated game.exe with a player record and its bitfield."""

    def __init__(self, exe=None):
        self.machine = checked_emu.CheckedEmu(str(exe) if exe else None)
        self.record = self.machine.alloc(0x40)
        self.bitfield = self.machine.alloc(0x100)
        # Unscripted bytes stay 0xFF so a bit taken from the class field
        # (byte 18 and up) reads a set mask instead of the model's zero.
        self.machine.mu.mem_write(self.bitfield, b"\xff" * 0x100)
        self.pointer_cell = self.machine.alloc(0x10)
        self.machine.w32(self.pointer_cell, self.bitfield)
        self.machine.w32(self.record + 4, self.pointer_cell)
        got = [self.machine.r32(MASK_TABLE + 4 * i) for i in range(8)]
        if got != [1 << i for i in range(8)]:
            raise RuntimeError(f"0x{MASK_TABLE:x} entries 0..7 are not 1 << i: {[hex(v) for v in got]}")


def fixed_cases():
    """First and last matches, duplicates, absence, and the count bound."""
    def case(rows, klass, count=None, bitfield=(0xFF, 0xFF, 0, 0)):
        return {"rows": rows, "class": klass,
                "count": len(rows) if count is None else count,
                "bitfield": list(bitfield)}

    return [
        case([(147, 1), (148, 2), (150, 3)], 147),                # first row
        case([(147, 1), (148, 2), (150, 3)], 150),                # last row
        case([(147, 1), (147, 2), (150, 3)], 147),                # duplicate: first wins
        case([(147, 1), (148, 2)], 999),                          # absent: bit 0
        case([(147, 1)], 147, count=0),                           # zero count: bit 0
        case([(147, 1)], 147, count=-1),                          # negative count: bit 0
        case([(147, 1), (148, 2)], 148, bitfield=(0xFB, 0xFF)),   # bit 2 clear in byte 0
        case([(147, 9), (148, 2)], 147, bitfield=(0xFF, 0x01)),   # bit 9 set in byte 1
        case([(147, 9), (148, 2)], 147, bitfield=(0xFF, 0xFE)),   # bit 9 clear in byte 1
        case([(147, 0)], 147, bitfield=(0x02, 0xFF)),             # bit 0 clear
    ]


def random_case(rng):
    rows = [(rng.choice((147, 148, 150, 155, 999, rng.randrange(0, 600))),
             rng.randrange(0, 16)) for _ in range(rng.choice((0, 1, 3, 5, 8)))]
    return {"rows": rows, "class": rng.choice((147, 148, 150, 155, 999, rng.randrange(0, 600))),
            "count": rng.choice((len(rows), len(rows), 0, -1, rng.randrange(-1, 9))),
            "bitfield": [rng.randrange(256) for _ in range(4)]}


def compare(rig, seed, count, mutation=None):
    """Runs the fixed and the random cases; returns the first difference or None."""
    rng = random.Random(seed)
    fixed = fixed_cases()
    for number in range(max(count, len(fixed))):
        one = fixed[number] if number < len(fixed) else random_case(rng)
        machine = rig.machine
        machine.w32(TABLE_COUNT, _u32(one["count"]))
        for slot in range(16):
            row = one["rows"][slot] if slot < len(one["rows"]) else (0, 0)
            machine.w32(TABLE + slot * 8, _u32(row[0]))
            machine.w32(TABLE + slot * 8 + 4, _u32(row[1]))
        for slot in range(4):
            value = one["bitfield"][slot] if slot < len(one["bitfield"]) else 0
            machine.mu.mem_write(rig.bitfield + slot, bytes([value]))
        got = machine.call(FUNC, ecx=rig.record, edx=_u32(one["class"]))
        want = expected(one, mutation)
        if got != want:
            return (f"case {number}: class {one['class']} with rows {one['rows']} "
                    f"(count {one['count']}, bitfield {[hex(b) for b in one['bitfield']]}) "
                    f"gives {got:#x}, the model says {want:#x}")
    return None


MUTATIONS = [
    "last_match",          # the last duplicate class wins instead of the first
    "absent_bit_one",      # an absent class takes bit 1 instead of bit 0
    "count_guard_dropped",  # a zero or negative count still scans the table
    "bit_from_class",      # the bit is read from the class field, not the bit field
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
    print(f"ok: {total} FUN_{FUNC:08x} congratulations bit cases, 0 differences")
    if args.mutation_check:
        for name in MUTATIONS:
            caught = compare(rig, args.seed, args.count, name)
            if not caught:
                raise SystemExit(f"FAIL mutation {name} was not caught")
            print(f"caught {name}: {caught[:140]}")


if __name__ == "__main__":
    main()
