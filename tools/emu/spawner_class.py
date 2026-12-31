# SPDX-License-Identifier: GPL-3.0-or-later
"""A generic spawner's class: game.exe's FUN_005e6020 against rules::spawner_class.

FUN_005e6020 runs whole, with FUN_00573520 (the unit's level) and FUN_00547bb0 (its region) for real on a
made unit, region and MonStats table; nothing is hooked. d2d's side is
tests/monsters/test_spawner_class_cases.cpp on the same cases.

    uv run python spawner_class.py inc 500 1 > ../../tests/spawner_class_cases.inc
    uv run python spawner_class.py --mutation-check

A case is `count mask low high`: the region's population types are MonStats rows 1 .. count, `mask` has bit
row set for those with genericSpawn (rows past count are there too, as joined types are), `low` / `high`
the unit seed. Its answer is `class low high`: -1 for class 0x1f0, and the seed after.
"""
# gaps-runs: 005e6020 00573520 00547bb0
import argparse
import random
import struct
import sys

import emu

PICK = 0x5E6020
ROWS, SLOTS, LEVEL, NONE = 0x1F8, 13, 2, 0x1F0


class Spawner:
    """A made unit, region and MonStats table for FUN_005e6020."""
    def __init__(self, patch=None):
        """An emulator, `patch` a mutant's (address, bytes)."""
        self.e = e = emu.Emu()
        if patch:
            address, code = patch
            e.mu.mem_write(address, code)
            e.mu.ctl_remove_cache(address, address + len(code))
        self.mark = e.brk

    def run(self, case):
        """FUN_005e6020 on the case: its class and the seed after."""
        count, mask, low, high = case
        e = self.e
        e.brk = self.mark
        stats, rows = e.alloc(0x1000), e.alloc(0x1A8 * ROWS)
        e.w32(0x744304, stats)
        tables = e.view("data_tables", stats)
        tables.monstats, tables.spawn_class_count = rows, ROWS
        for row in range(1, SLOTS + 1):
            e.mu.mem_write(rows + 0x1A8 * row + 0xE, bytes([0x20 if mask >> row & 1 else 0]))
        region = e.alloc(0x14 + 0x34 * SLOTS)
        e.mu.mem_write(region + 0x10, bytes([count]))
        for slot in range(SLOTS):
            e.mu.mem_write(region + 0x14 + 0x34 * slot, struct.pack("<h", slot + 1))
        game, unit, data, out = e.alloc(0x200), e.alloc(0x100), e.alloc(0x80), e.alloc(4)
        e.w32(game + 0xF0 + 4 * LEVEL, region)
        fields = e.view("unit", unit)
        fields.type, fields.data = 1, data
        fields.seed_low, fields.seed_high = low, high
        e.view("monster_data", data).level = LEVEL
        found = e.call(PICK, out, ecx=game, edx=unit, require_return=True) & 0xFF
        picked = e.r32(out)
        if not found:
            return "none"
        return f"{-1 if picked == NONE else picked} {fields.seed_low} {fields.seed_high}"


def cases(count, seed):
    """`count` random regions and seeds from `seed`."""
    rng = random.Random(seed)
    out = []
    for _ in range(count):
        types = rng.randrange(0, SLOTS + 1)
        mask = 0
        chance = rng.choice((0.0, 0.1, 0.4, 0.9))
        for row in range(1, SLOTS + 1):
            mask |= int(rng.random() < chance) << row
        out.append((types, mask, rng.getrandbits(32), rng.getrandbits(32)))
    return out


def answers(todo, patch=None):
    """game.exe's answer to each case; a mutant that runs off answers an error."""
    spawner = Spawner(patch)
    out = []
    for case in todo:
        try:
            out.append(spawner.run(case))
        except Exception as error:                          # a mutant may run off: no answer, so not caught by it
            if not patch:
                raise
            out.append(f"error {type(error).__name__}")
    return out


MUTANTS = {
    "the fallback takes a row without genericSpawn (0x5e6139 jne -> je)": (0x5E6139, b"\x74"),
    "the drawn row is taken without the flag (0x5e60f0 je never taken)": (0x5E60F0, b"\x90\x90"),
    "the fallback answers class 0x1c5 (0x5e6168)": (0x5E6169, struct.pack("<I", 0x1C5)),
    "no seed step kept for a power of two (0x5e60b7)": (0x5E60B7, b"\x90\x90\x90"),
}


def main():
    """Writes the fixture, or runs the cases and the mutants."""
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("mode", nargs="?", choices=["inc"])
    parser.add_argument("count", nargs="?", type=int, default=500)
    parser.add_argument("seed", nargs="?", type=int, default=1)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    todo = cases(args.count, args.seed)
    real = answers(todo)
    if "none" in real:
        raise SystemExit("FUN_005e6020 answered none")
    if args.mode == "inc":
        print(f"// Written by tools/emu/spawner_class.py inc {args.count} {args.seed}; game.exe's answers.")
        for case, answer in zip(todo, real):
            print(f'{{ "{" ".join(map(str, case))}", "{answer}" }},')
        return 0
    print(f"ok: {len(todo)} cases run, every one answered a class")
    if args.mutation_check:
        missed = 0
        for name, patch in MUTANTS.items():
            differ = sum(a != b and not b.startswith("error") for a, b in zip(real, answers(todo, patch), strict=True))
            print(f"{'caught' if differ else 'MISSED'}: {name}: {differ} differ")
            missed += not differ
        return 1 if missed else 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
