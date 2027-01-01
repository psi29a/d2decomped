# SPDX-License-Identifier: GPL-3.0-or-later
# gaps-runs: 005df400 005df680
"""Where the random walks FUN_005df400 and FUN_005df680 set out for, game.exe's answers for d2d's.

    uv run python offset_walks.py                                  # run the cases, compare with the committed file
    uv run python offset_walks.py inc 160 7 > ../../tests/offset_walks_cases.inc
    uv run python offset_walks.py --mutation-check

FUN_005df400 walks about the unit itself (the pets' wander); FUN_005df680 about its target, on the unit's seed (the
thinks' walks around). Real: both, with the units' spots and the seed's draws. Hooked: the path calls (FUN_00649070,
FUN_005a7e60), the slowed test (FUN_00639df0 state 0x3c: the case's answer, FUN_005a61f0) and the move itself
(FUN_005a7c20), whose point is recorded.

A case line: `walk reach x y seed_low seed_high | off_x off_y | low high`, the offset from (x, y), the centre. d2d
replays it in tests/monsters/test_offset_walks.cpp (rules::PetFollow::wander, rules::think_wander).
"""
import os
import random
import sys

import emu

WALKS = {400: 0x5DF400, 680: 0x5DF680}
CTX, INIT, MOVE, HAS_STATE, SLOWED_CTX = 0x649070, 0x5A7E60, 0x5A7C20, 0x639DF0, 0x5A61F0
# Byte patches the cases must notice: the low bit each walk reads for the axis, then for the y sign.
MUTANTS = {"df400_axis": (0x5DF486, b"\x02"), "df400_sign": (0x5DF4E6, b"\x02"),
           "df680_axis": (0x5DF70C, b"\x02"), "df680_sign": (0x5DF765, b"\x02")}
REACHES = (0, 1, 2, 3, 4, 5, 6, 7, 8, 10, 12, 16, 20, 33, 64, 128, 255)
USAGE = "usage: offset_walks.py [inc N SEED | --mutation-check]"
CASES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "../../tests/offset_walks_cases.inc")


def gen(count, seed):
    """Deterministic cases, the two walks in turn."""
    rng = random.Random(seed)
    return [(400 if index % 2 else 680, REACHES[index // 2 % len(REACHES)], rng.randrange(300, 20000),
             rng.randrange(300, 20000), rng.getrandbits(32), rng.getrandbits(32)) for index in range(count)]


class Rig:
    """One emulator with a unit, its target and the move recorded."""
    def __init__(self, mutant=None):
        """A fresh Emu with the path calls and the move hooked, patched by a mutant."""
        e = self.e = emu.Emu()
        if mutant:
            at, patch = MUTANTS[mutant]
            e.mu.mem_write(at, patch)
        self.game = e.alloc(0x200)
        self.pos = {}
        self.unit, self.unit_path = self.make()
        self.target, self.target_path = self.make()
        self.moves, self.slowed = [], 0
        e.hook(0x6488C0, lambda e: self.pos[e.arg(0)][0], 1)
        e.hook(0x648900, lambda e: self.pos[e.arg(0)][1], 1)
        e.hook(CTX, lambda e: 0, 2)
        e.hook(INIT, lambda e: 0, 3)
        e.hook(HAS_STATE, lambda e: self.slowed, 2)
        e.hook(SLOWED_CTX, lambda e: 0, 0)
        e.hook(MOVE, self.move, 3)

    def make(self):
        """A monster and its path."""
        e = self.e
        address, path = e.alloc(0x100), e.alloc(0x100)
        unit = e.view("unit", address)
        unit.type, unit.path = 1, path
        return address, path

    def move(self, e):
        """FUN_005a7c20: record the point set out for."""
        data = e.arg(1)
        self.moves.append((e.r32(data + 0xC), e.r32(data + 0x10)))
        return 1

    def run(self, case):
        """(off_x, off_y, seed low, seed high)."""
        walk, reach, x, y, low, high = case
        e = self.e
        centre = self.unit_path if walk == 400 else self.target_path
        self.pos = {self.unit_path: (1, 1), self.target_path: (2, 2)}
        self.pos[centre] = (x, y)
        e.w32(self.unit + 0x20, low)
        e.w32(self.unit + 0x24, high)
        self.moves, self.slowed = [], reach & 1          # FUN_005df680's two move types, by the state
        e.call(WALKS[walk], 0 if walk == 400 else self.target, reach, ecx=self.game, edx=self.unit, limit=100_000)
        if len(self.moves) != 1:
            raise RuntimeError(f"{case}: moves {self.moves}")
        to_x, to_y = self.moves[0]
        signed = lambda value: (value + 0x80000000) % 0x100000000 - 0x80000000
        return signed(to_x - x), signed(to_y - y), e.r32(self.unit + 0x20), e.r32(self.unit + 0x24)


def line(case, outcome):
    """The case and game.exe's outcome as a case-file line."""
    off_x, off_y, low, high = outcome
    return " ".join(map(str, case)) + f" | {off_x} {off_y} | {low} {high}"


def differences(rows, mutant=None):
    """How many lines game.exe (patched by a mutant) no longer gives."""
    rig = Rig(mutant)
    bad = 0
    for row in rows:
        case = tuple(map(int, row.split("|")[0].split()))
        bad += line(case, rig.run(case)) != row
    return bad


def main(args):
    """inc writes the case file; else compare with it, and with --mutation-check the mutants."""
    if args[:1] == ["inc"] and len(args) == 3:
        rig = Rig()
        print("// tools/emu/offset_walks.py inc: game.exe's FUN_005df400 and FUN_005df680, a case a line.")
        for case in gen(int(args[1]), int(args[2])):
            print(f'"{line(case, rig.run(case))}",')
        return 0
    if args not in ([], ["--mutation-check"]):
        sys.exit(USAGE)
    with open(CASES, encoding="utf-8") as cases:
        rows = [row.strip()[1:-2] for row in cases if row.startswith('"')]
    bad = differences(rows)
    if bad or not rows:
        print(f"FAIL: {bad} of {len(rows)} cases differ from game.exe")
        return 1
    print(f"ok: {len(rows)} walks")
    if args:
        for mutant in MUTANTS:
            caught = differences(rows, mutant)
            if not caught:
                print(f"FAIL: mutant {mutant} was not caught")
                return 1
            print(f"caught: {mutant}: {caught} cases")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
