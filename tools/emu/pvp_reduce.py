# SPDX-License-Identifier: GPL-3.0-or-later
"""game.exe's reduction of a player's blow on a player as the oracle: FUN_0057c1e0 on a damage
record whose attacker and defender are both players (unit type 0), so FUN_0057c060's pair
percent is 17 (0x57c089 -> 0x57c0b6, no calls), then FUN_0057bf80 field by field: the flat
reduction (stat 34 on the physical, stat 35 on fire, lightning, cold and magic) before the
percent (stat 36 on the physical, the resistances 39 / 41 / 43 / 37 on the elements), a
field left under 0 stored and summed into the total (+0x4c).

    uv run python pvp_reduce.py gen 4000 20261202 > cases.tsv
    uv run python pvp_reduce.py game cases.tsv > game.tsv
    ../../build/tests/test_pvp --reduce cases.tsv > d2d.tsv     # tests/test_pvp.cpp
    uv run python pvp_reduce.py compare cases.tsv game.tsv d2d.tsv

A case is `id physical fire lightning cold magic dr_pct dr_flat mdr res_fire res_light
res_cold res_magic`: the physical in 256ths, each element in whole points (the record's
field is it << 8). `game` and d2d's test print `id total`: the record's total in 256ths,
clamped at 0 as the life stat takes it (0057c852).

Hooked (not the claim): the stat getter FUN_00625480 (the defender's stats above, every
other 0), the difficulty row FUN_00611d30 (a zeroed row) and the calls FUN_0057c1e0 makes
that don't touch the record (the absorb events: none are on the unit). The claim runs:
FUN_0057c1e0, FUN_0057c060, FUN_0057bf80, FUN_0057be00.

Not covered: the to-hit and the defender's rolls (FUN_0057ec10, FUN_0057dfb0), poison,
the absorbs (stats 142..149), Energy Shield, a missile's +0x54 frame rate.
"""
import random
import sys

STATS = (36, 34, 35, 39, 41, 43, 37)        # the defender's: dr %, dr flat, mdr, fire, light, cold, magic resist
FIELDS = (0x10, 0x1c, 0x24, 0x20)           # fire, lightning, cold, magic


def gen(count, seed):
    rng = random.Random(seed)
    for index in range(count):
        physical = rng.choice([0, rng.randint(1, 255), rng.randint(256, 400 << 8)])
        elements = [rng.choice([0, 0, rng.randint(1, 300)]) for _ in FIELDS]
        dr_pct = rng.choice([0, rng.randint(1, 50)])
        dr_flat, mdr = rng.choice([0, rng.randint(1, 40)]), rng.choice([0, rng.randint(1, 40)])
        res = [rng.choice([0, rng.randint(-100, 75)]) for _ in range(4)]
        print(index, physical, *elements, dr_pct, dr_flat, mdr, *res)


def parse(line):
    return [int(word) for word in line.split()]


class Oracle:
    def __init__(self):
        import emu
        self.e = e = emu.Emu()
        self.stats = {}
        zero_row = e.alloc(0x400)
        e.hook(0x625480, lambda e: self.stats.get((e.arg(0), e.arg(1)), 0) & 0xFFFFFFFF, 3)
        e.stub(0, {0x625500: 3, 0x535bc0: 0, 0x620bb0: 1, 0x639df0: 2, 0x639e30: 3, 0x6277e0: 2, 0x626cd0: 1, 0x40b480: 3,
                   0x63ee90: 1, 0x63e990: 1, 0x63e940: 1})
        e.stub(zero_row, {0x611d30: 1})
        self.game = e.alloc(0x1000)
        self.attacker = e.alloc(0x200)
        e.view("unit", self.attacker).type = 0

    def run(self, case):
        e = self.e
        _, physical, *rest = case
        elements, defender = rest[:4], rest[4:]
        unit_addr = e.alloc(0x200)
        unit = e.view("unit", unit_addr)
        unit.type, unit.mode = 0, 1
        self.stats.clear()
        for stat, value in zip(STATS, defender):
            self.stats[(unit_addr, stat)] = value
        record_addr = e.alloc(0x100)
        record = e.view("damage", record_addr)
        record.flags, record.physical = 1 | 4, physical
        for offset, value in zip(FIELDS, elements):
            e.w32(record_addr + offset, value << 8)
        e.call(0x57c1e0, unit_addr, record_addr, ecx=self.game, edx=self.attacker)
        return max(record.total, 0)


def read(path):
    with open(path) as file:
        return {int(line.split()[0]): line.split()[1:] for line in file if line.strip()}


def compare(cases, game, d2d):
    expected, actual = read(game), read(d2d)
    for name, results in (("game", expected), ("d2d", actual)):
        missing, extra = set(cases) - set(results), set(results) - set(cases)
        if missing or extra or not cases:
            print(f"{name}: {len(results)} results for {len(cases)} cases ({len(missing)} missing, {len(extra)} not a case)")
            return 1
    differ = [index for index in expected if expected[index] != actual.get(index)]
    for index in differ[:20]:
        print(f"{index}: case {cases[index]} game {expected[index]} d2d {actual.get(index)}")
    print(f"{len(expected)} cases, {len(differ)} differ")
    return 1 if differ else 0


def main():
    if len(sys.argv) >= 4 and sys.argv[1] == "gen":
        gen(int(sys.argv[2]), int(sys.argv[3]))
        return 0
    if len(sys.argv) >= 3 and sys.argv[1] == "game":
        oracle = Oracle()
        with open(sys.argv[2]) as file:
            for line in file:
                if line.strip():
                    case = parse(line)
                    print(case[0], oracle.run(case))
        return 0
    if len(sys.argv) >= 5 and sys.argv[1] == "compare":
        with open(sys.argv[2]) as file:
            cases = {parse(line)[0]: line.strip() for line in file if line.strip()}
        return compare(cases, sys.argv[3], sys.argv[4])
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main())
