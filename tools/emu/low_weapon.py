# SPDX-License-Identifier: GPL-3.0-or-later
"""A new low-quality weapon's base damage: FUN_005c2d40's weapon branch, run by game.exe's own code.

    uv run python low_weapon.py [--mutation-check]

FUN_005c2d40 (ECX the item) runs for real past its hooked set-up (FUN_006375b0, FUN_006335f0, FUN_00627d90,
FUN_0045c390, FUN_00629df0; FUN_00629930 says no durability) on a weapon (FUN_00629bb0(item, 0x2d): 1). The
item's stats 0x15..0x18, 0x9f, 0xa0 are scripted (FUN_006253b0 / FUN_00625500), the writes recorded
(FUN_00627260), the throwable flag (FUN_0062ba80) scripted; FUN_005c0d40 runs for real. The claim, d2d's
rules::weapon_base_damage with `fresh`: each of 0x15..0x18 x 75 / 100 (toward zero), at least 1 for
0x15 / 0x17 and 2 for 0x16 / 0x18; a throwable's 0x9f the same at least 2 and 0xa0 at least 1.

`--mutation-check` breaks the model one defect at a time and requires each to differ.
"""
import argparse
import random
import sys

import emu

ENTRY = 0x5C2D40
MUTATIONS = ("throw-floors-swapped", "melee-floor-one", "no-throw")


def model(stats, throwable, mutation=None):
    """The writes FUN_005c2d40 makes: {stat: value}."""
    def scaled(value, floor):
        product = value * 75
        cut = product // 100 if mutation == "floor-division" else int(product / 100)
        return max(cut, floor)
    out = {}
    for stat, floor in ((0x16, 2), (0x15, 1), (0x18, 2), (0x17, 1)):
        out[stat] = scaled(stats[stat], 1 if mutation == "melee-floor-one" else floor)
    if throwable and mutation != "no-throw":
        low, high = (1, 2) if mutation == "throw-floors-swapped" else (2, 1)
        out[0x9F] = scaled(stats[0x9F], low)
        out[0xA0] = scaled(stats[0xA0], high)
    return out


class Rig:
    def __init__(self):
        self.e = m = emu.Emu()
        self.item = m.alloc(0x100)
        self.stats, self.writes, self.throwable = {}, {}, 0
        count = m.alloc(0x10)
        m.w32(count, 4)                                   # LowQualityItems' row count (0x5c2d7c reads it)
        m.hook(0x6375B0, lambda _: count, 0)
        m.hook(0x6335F0, lambda _: 0x1234, 1)
        m.hook(0x627D90, lambda _: self.item + 0x20, 1)
        m.hook(0x45C390, lambda _: 0, 0)
        m.hook(0x629DF0, lambda _: 0, 2)
        m.hook(0x629930, lambda _: 0, 1)
        m.hook(0x629BB0, lambda cur: 1 if cur.arg(1) == 0x2D else 0, 2)
        m.hook(0x6253B0, lambda cur: self.stats.get(cur.arg(1), 0) & 0xFFFFFFFF, 3)
        m.hook(0x625500, lambda cur: self.stats.get(cur.arg(1), 0) & 0xFFFFFFFF, 3)
        m.hook(0x627260, self._set, 4)
        m.hook(0x62BA80, lambda _: self.throwable, 1)
        m.hook(0x5C1260, lambda _: 0, 0)

    def _set(self, cur):
        word = cur.arg(2) & 0xFFFFFFFF
        self.writes[cur.arg(1)] = word - 0x100000000 if word & 0x80000000 else word
        return 0

    def run(self, stats, throwable):
        self.stats, self.writes, self.throwable = stats, {}, int(throwable)
        self.e.w32(self.item + 4, 7)
        self.e.call(ENTRY, ecx=self.item)
        return self.writes


def cases(count, seed):
    rng = random.Random(seed)
    pick = lambda: rng.choice((0, 1, 2, 3, 4, 5, 7, 10, 40, 255, rng.randint(0, 300), -5))
    for _ in range(count):
        yield {stat: pick() for stat in (0x15, 0x16, 0x17, 0x18, 0x9F, 0xA0)}, rng.random() < 0.5


def check(rig, mutation=None):
    return [(case, got) for case in cases(2000, 1) if (got := rig.run(*case)) != model(*case, mutation)]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    rig = Rig()
    wrong = check(rig)
    if wrong:
        for case, got in wrong[:6]:
            print(f"differ {case}: game.exe {got}, model {model(*case)}")
        sys.exit(f"{len(wrong)} cases differ")
    print("ok: 2000 FUN_005c2d40 weapon cases, no difference")
    if args.mutation_check:
        for name in MUTATIONS:
            if not check(rig, name):
                sys.exit(f"mutation {name} was not caught")
            print(f"mutation {name}: failed as required")
    return 0


if __name__ == "__main__":
    sys.exit(main())
