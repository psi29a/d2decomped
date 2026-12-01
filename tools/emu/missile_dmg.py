# SPDX-License-Identifier: GPL-3.0-or-later
"""A missile's damage functions (Missiles.txt pSrvDmgFunc, table 0x73c960) by game.exe 1.14d's own code.

    uv run python missile_dmg.py inc [N] [SEED] > ../../tests/missile_damage_cases.inc
    uv run python missile_dmg.py check [N] [SEED]

FUN_005ad050 (1), FUN_005ad1b0 (2), FUN_005ad290 (4), FUN_005ad3e0 (7), FUN_005ad4a0 (9), FUN_005ad2b0 (10),
FUN_005ad0f0 (12) and FUN_005ad630 (14) are called through the table, (game, missile, unit, record), on a synthetic
Missiles.txt / Skills.txt row. Run for real with them: the field add (0x5a9270), the record clear (0x5a91c0), the row's
EType (0x64b0c0), MulDiv (0x483360), the seed roll (0x45c390) and the skill's Param1 + (level - 1) x Param2 (0x4e6ca0).
Hooked (inputs): the owner, DmgCalc1's value, the missile's skill, level and stat, the second element roll (0x5a8c70)
and MonStats2's flags. `inc` prints tests/test_missile_damage.cpp's cases; `check` compares with a model instead and
prints the counts. No MPQ is read.
"""
import argparse
import os
import random
import sys
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EDX

import emu

TABLE_PTR, DMG_TABLE = 0x744304, 0x73C960
FIELDS = {1: 0x10, 2: 0x1C, 3: 0x20, 4: 0x24}        # EType -> the record's field: fire, lightning, magic, cold
FUNCTIONS = (1, 2, 4, 7, 9, 10, 12, 14)
MASK = 0xFFFFFFFF
ROW = 5
MAX_CASES = 100000
STALE = 99999                                        # a field 12 must clear


def s32(value):
    """A dword as a signed int."""
    value &= MASK
    return value - (1 << 32) if value >> 31 else value


class Game:
    """The emulated functions, their two table rows and hooked inputs."""

    def __init__(self, exe):
        """Map game.exe, build the rows, hook the inputs."""
        self.e = e = emu.Emu(str(exe)) if exe else emu.Emu()
        tables = e.alloc(0x1000)
        e.w32(TABLE_PTR, tables)
        self.missiles, self.skills = e.alloc(8 * 0x1A4), e.alloc(8 * 0x23C)
        for offset, value in ((0xB64, self.missiles), (0xB6C, 8), (0xB98, self.skills), (0xBA0, 8)):
            e.w32(tables + offset, value)
        self.unit, self.missile, self.record, self.owner = (e.alloc(0x100) for _ in range(4))
        self.calc = self.level = self.stat = self.again = 0
        self.flags = {}
        e.hook(0x552FD0, lambda m: self.owner, 0)
        e.hook(0x64B7C0, lambda m: self.calc, 5)
        e.hook(0x64A280, lambda m: ROW, 1)
        e.hook(0x64A210, lambda m: self.level, 1)
        e.hook(0x625480, lambda m: self.stat, 3)
        e.hook(0x5A8C70, lambda m: self.again, 2)
        e.hook(0x4638A0, lambda m: self.flags.get(m.mu.reg_read(UC_X86_REG_EDX), 0), 0)

    def run(self, func, record, par1=0, par2=0, etype=0, seed=(0, 0), kind=1):
        """Fill the row and the record ({offset: dword}), call slot `func`; the record is left in memory."""
        e, row = self.e, self.missiles + ROW * 0x1A4
        e.w32(row + 0x78, par1 & MASK)
        e.w32(row + 0x7C, par2 & MASK)
        e.mu.mem_write(row + 0xE4, bytes([etype]))
        for offset, value in ((0, 3), (4, ROW), (0x20, seed[0]), (0x24, seed[1])):
            e.w32(self.missile + offset, value)
        e.w32(self.unit, kind)
        e.mu.mem_write(self.record, bytes(0x70))
        for offset, value in record.items():
            e.w32(self.record + offset, value & MASK)
        e.call(e.r32(DMG_TABLE + 4 * func), self.unit, self.record, edx=self.missile, limit=100000)

    def field(self, offset):
        """A signed dword of the record."""
        return s32(self.e.r32(self.record + offset))

    def move(self, func, pct, phys, etype, value):
        """1 / 12: the physical and the element's field after; `value` is the field before (1) or the second roll (12)."""
        self.calc, self.again = pct, value
        self.run(func, {8: phys, 0x30: 77, FIELDS[etype]: value if func == 1 else STALE}, etype=etype)
        cleared = func == 12 and pct > 0 and etype != 4   # a cold row keeps its lengths (0x5a9234)
        assert self.field(0x30) == (0 if cleared else 77)
        return self.field(8), self.field(FIELDS[etype]), 0

    def cold(self, func, par1, length):
        """2 / 4 / 10: the freeze and chill lengths."""
        self.stat = length
        self.run(func, {0x30: length}, par1=par1)
        return self.field(0x34), self.field(0x30), 0

    def stun(self, func, par1, level, skill1, skill2):
        """7 / 9: the stun length and hit class."""
        self.level = level
        self.e.w32(self.skills + ROW * 0x23C + 0x148, skill1 & MASK)
        self.e.w32(self.skills + ROW * 0x23C + 0x14C, skill2 & MASK)
        self.run(func, {0x44: 1}, par1=par1)
        return self.field(0x44), self.field(0x60), 0

    def knock(self, par1, par2, kind, size, seed):
        """14: result flag 8 set, and the missile's seed after. `size` bit 0 MonStats2 small, bit 1 large."""
        self.flags = {10: size & 1, 11: size >> 1}
        self.run(14, {}, par1=par1, par2=par2, seed=seed, kind=kind)
        return self.field(4) & 0xFFFF, self.e.r32(self.missile + 0x20), self.e.r32(self.missile + 0x24)


def muldiv100(value, times):
    """FUN_00483360(value, times, 100): a value over 0x100000 is divided first, a times over 0x10000 too."""
    if value > 0x100000 and 100 <= value >> 4:
        return value // 100 * times
    return abs(value * times) // 100 * (1 if value * times >= 0 else -1)


def build(rng, count):
    """(func, four inputs, the seed) by function in turn, over the play range and past it."""
    for index in range(count):
        func = FUNCTIONS[index % len(FUNCTIONS)]
        if func in (1, 12):
            pct = rng.choice((rng.randint(-5, 110), 3, 41, 100))
            phys = rng.choice((0, rng.randint(1, 4000), rng.randint(1, 1 << 24)))
            yield func, pct, phys, rng.choice((1, 2, 3, 4)), rng.randint(1, 1 << 20), 0, 0
        elif func in (2, 4, 10):
            yield func, rng.choice((-9, 0, 25, 100, 250)), rng.choice((0, 100, rng.randint(1, 5000))), 0, 0, 0, 0
        elif func in (7, 9):
            yield func, rng.choice((-1, 0, 0, rng.randint(1, 300))), rng.randint(0, 60), rng.randint(-5, 200), rng.randint(0, 40), 0, 0
        else:
            yield (func, rng.choice((-1, 0, 1, 1, 2, 5)), rng.choice((-5, 0, 10, 30, 50, 120)), rng.choice((0, 1, 1, 1)), rng.randint(0, 3),
                   rng.getrandbits(32), rng.getrandbits(32))


def answer(game, case):
    """game.exe's three answers to a case."""
    func, *rest = case
    if func in (1, 12):
        return game.move(func, *rest[:4])
    if func in (2, 4, 10):
        return game.cold(func, *rest[:2])
    if func in (7, 9):
        return game.stun(func, *rest[:4])
    return game.knock(*rest[:4], rest[4:6])


def model(case):
    """The answers rules::missile_damage.hpp should give."""
    func, par1, par2, third, fourth, low, high = case
    if func in (1, 12):
        pct, phys, value = par1, par2, fourth
        if pct <= 0:
            return phys, value if func == 1 else STALE, 0
        moved = min(muldiv100(phys, min(pct, 100)), phys)
        return phys - moved if func == 1 else 0, value + moved, 0
    if func in (2, 4, 10):
        return {2: (muldiv100(par2, max(par1, 0)), 0, 0), 4: (par2, 0, 0), 10: (par2, par2, 0)}[func]
    if func in (7, 9):
        by_level = third + (par2 - 1) * fourth if par2 > 0 else 0
        return par1 if par1 > 0 else by_level if func == 7 else fourth, 0x60, 0
    small, large = fourth & 1, fourth >> 1
    if third == 0:
        chance = par2 if par1 >= 1 else 0
    elif par1 < 1:
        chance = par2 if small else 0
    elif par1 == 1:
        chance = par2 * 2 if small else 0 if large else par2
    else:
        chance = par2 * 3 if small else par2 if large else par2 * 2
    if chance <= 0:
        return 0, low, high
    product = low * 0x6AC690C5 + high
    return 8 if (product & MASK) % 100 < chance else 0, product & MASK, product >> 32


def main():
    """Parse, run, print."""
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("mode", choices=("inc", "check"))
    parser.add_argument("count", nargs="?", type=int, default=1600)
    parser.add_argument("seed", nargs="?", type=int, default=20261130)
    parser.add_argument("--exe", type=Path, default=os.environ.get("D2_GAME_EXE"))
    args = parser.parse_args()
    if not 0 < args.count <= MAX_CASES:
        raise SystemExit(f"count: 1..{MAX_CASES}")
    game = Game(args.exe)
    if args.mode == "inc":
        print("// game.exe 1.14d's pSrvDmgFunc functions, by tools/emu/missile_dmg.py inc.")
        print("// func, four inputs, the seed, then the answers: 1 / 12 pct, physical, EType, field (12: second roll) -> physical, field;")
        print("// 2 / 4 / 10 dParam1, length -> freeze, chill; 7 / 9 dParam1, level, Param1, Param2 -> stun, hit class;")
        print("// 14 dParam1, dParam2, unit type, small + 2 x large -> flag, seed after.")
    wrong = 0
    counts = {}
    for case in build(random.Random(args.seed), args.count):
        got = answer(game, case)
        counts[case[0]] = counts.get(case[0], 0) + 1
        if args.mode == "inc":
            inputs = ", ".join(str(value) for value in case[:5])
            print(f"{{ {inputs}, {case[5]}u, {case[6]}u, {got[0]}, {got[1] & MASK}u, {got[2] & MASK}u }},")
        elif tuple(value & MASK for value in got) != tuple(value & MASK for value in model(case)):
            wrong += 1
            print("differ", case, "game.exe", got, "model", model(case), file=sys.stderr)
    if args.mode == "check":
        print(", ".join(f"{func}: {total}" for func, total in sorted(counts.items())), "cases,", wrong, "differ")
    return 1 if wrong else 0


if __name__ == "__main__":
    sys.exit(main())
