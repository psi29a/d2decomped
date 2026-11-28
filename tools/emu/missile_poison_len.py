# SPDX-License-Identifier: GPL-3.0-or-later
"""A missile's poison length on its hit: FUN_005a89a0, run by game.exe's own code.

    uv run python missile_poison_len.py [--mutation-check]

FUN_005a89a0 (the missile, 0, the hit record) builds the hit from the missile's stats; the
missile got them from its record (FUN_0064ac60: +0x3c as stat 0x3b poisonlength, +0x40 as
0x146 poison_count), which FUN_0064a930 filled from the owner: stat 0x65 when over 0 into
+0x3c, else 0x3b into +0x3c and 0x146 into +0x40. The claim: the hit's poison length
(record +0x2c) is stat 0x3b, divided by stat 0x146 toward zero when that is over 1
(0x5a8a7d..0x5a8aa0). The stat getter is life_apply.py's (a scripted dict).

The rule d2d ports (rules::missile_record's poison_count, player_blow's missile path).
`--mutation-check` breaks the model one defect at a time and requires each to differ.
"""
import argparse
import random
import sys

import life_apply

MUTATIONS = ("no-divide", "ceil", "floor")


def model(length, count, mutation=None):
    """The hit's poison length, as d2d ports it."""
    if mutation == "no-divide" or count <= 1:
        return length
    if mutation == "ceil":
        return -(-length // count)
    if mutation == "floor":
        return length // count
    return int(length / count)


class Rig(life_apply.Game):
    def __init__(self):
        super().__init__()
        self.missile = self.e.alloc(0x100)

    def run(self, length, count):
        e = self.e
        self.reset(1000, 0, 0)
        self.stats[(self.missile, 0x39)] = 256
        self.stats[(self.missile, 0x3a)] = 512
        self.stats[(self.missile, 0x3b)] = length & 0xFFFFFFFF
        self.stats[(self.missile, 0x146)] = count & 0xFFFFFFFF
        e.mu.mem_write(self.rec, b"\0" * 0x80)
        e.call(0x5A89A0, self.missile, 0, self.rec)
        return e.s32(self.rec + 0x2C)


def cases(count, seed):
    rng = random.Random(seed)
    for _ in range(count):
        yield rng.choice((0, 1, 50, 75, 100, 101, 250, rng.randint(-300, 3000))), rng.choice((0, 1, 2, 3, 4, 7, -1, rng.randint(-5, 9)))


def check(rig, mutation=None):
    return [(case, got) for case in cases(2000, 1) if (got := rig.run(*case)) != model(*case, mutation)]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    rig = Rig()
    wrong = check(rig)
    if wrong:
        for case, got in wrong[:10]:
            print(f"differ {case}: game.exe {got}, model {model(*case)}")
        sys.exit(f"{len(wrong)} cases differ")
    print("ok: 2000 FUN_005a89a0 poison-length cases, no difference")
    if args.mutation_check:
        for name in MUTATIONS:
            if not check(rig, name):
                sys.exit(f"mutation {name} was not caught")
            print(f"mutation {name}: failed as required")
    return 0


if __name__ == "__main__":
    sys.exit(main())
