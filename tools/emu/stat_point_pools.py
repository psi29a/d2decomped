# SPDX-License-Identifier: GPL-3.0-or-later
# gaps-runs: 0054bd10 00570a80 00570b60 00570c80 00570d60
"""A stat point spent and Akara's reset, with life, mana and stamina, as the oracle.

    uv run python stat_point_pools.py gen 20000 3 > cases.tsv
    uv run python stat_point_pools.py game cases.tsv > g.txt   # each case line + game.exe's stats after
    ../../build/tests/test_stat_point_pools cases.tsv | diff g.txt -
    uv run python stat_point_pools.py gen 1000 1 > f.tsv        # the fixture test_stat_point_pools checks
    uv run python stat_point_pools.py game f.tsv > fg.txt
    uv run python stat_point_pools.py inc fg.txt > ../../tests/stat_point_pools_cases.inc

The spend is the server's C->S 0x3a handler, FUN_0054bd10 (EDX = the
player, packet byte 1 the stat, byte 2 the count less one): one point at a
time through FUN_00570d60 until stat 4 runs out. Strength and dexterity
are + 1 there; energy is FUN_00570a80 and vitality FUN_00570b60 with EAX =
1. The reset is FUN_00570c80 (EDX = the player): each stat's CharStats base
(+0x30 strength, +0x32 energy, +0x31 dexterity, +0x33 vitality) less its
base value, the difference to or from stat 4, energy and vitality through
FUN_00570a80 / FUN_00570b60 with EAX = that difference.

FUN_00570a80 and FUN_00570b60 do nothing for 0. Otherwise they move the
points, add the CharStats quarters (+0x48 mana, +0x46 life, +0x47 stamina,
x 64) to the max and, for a rise, to the current, then each pool's total
current (FUN_00625480) above its total max is set to that max
(FUN_00627260): 0x570b1b, 0x570c0b, 0x570c5e.

All of that runs for real on a one-row CharStats table at 0x744304. The
stat accessors are hooked on a plain model: base values, plus the gear's
flat share of the three maxima. FUN_006272b0 adds to a base (nothing for
0), FUN_00627260 sets one, FUN_006253b0 reads it and FUN_00625480 reads
base + gear; FUN_0064c040 (the refresh after strength or dexterity) does
nothing. A max raised by a % (item_maxhp_percent) is not modelled.

A case line is `id op stat count lq sq mq bstr bene bdex bvit str ene dex
vit pts life maxlife glife mana maxmana gmana stam maxstam gstam`: op 0
spends `count` points on `stat`, op 1 is the reset; the CharStats quarters
(life, stamina, mana) and bases; the base stats and stat 4; each pool's
current, base max and gear share (256ths). `game` prints the line and then
str ene dex vit pts life maxlife mana maxmana stam maxstam after, the maxima
as totals (base + gear), which is what d2d's character stats hold. d2d's
side is rules::spend_stat_points / rules::respec (tests/test_stat_point_pools.cpp).
"""
import random
import struct
import sys

import emu

HANDLER, SPEND, RESET = 0x54BD10, 0x570D60, 0x570C80
ADD, SET, TOTAL, BASE, REFRESH = 0x6272B0, 0x627260, 0x625480, 0x6253B0, 0x64C040
TABLES = 0x744304
FIELDS = ("op", "stat", "count", "lq", "sq", "mq", "bstr", "bene", "bdex", "bvit", "str", "ene", "dex", "vit", "pts",
          "life", "maxlife", "glife", "mana", "maxmana", "gmana", "stam", "maxstam", "gstam")
LIMIT = 200000


def s32(value):
    value &= 0xFFFFFFFF
    return value - (1 << 32) if value >> 31 else value


def pool(rng, whole):
    """(current, base max, gear) in 256ths, the current from the corners a player reaches."""
    top = whole * 256 + rng.choice((0, 0, rng.randrange(256)))
    gear = rng.choice((0, 0, rng.randrange(1, 400) * 256))
    total = top + gear
    kind = rng.random()
    if kind < 0.3:
        current = total                                   # full
    elif kind < 0.5:
        current = total + 0x100                           # a stamina potion's (0x5bef4e)
    elif kind < 0.6:
        current = total + rng.randrange(1, 0x2000)        # over the max some other way
    elif kind < 0.7:
        current = rng.choice((0, top, top + 0x100))
    else:
        current = rng.randrange(0, total + 1)
    return current, top, gear


def gen(count, seed):
    rng = random.Random(seed)
    for case in range(count):
        op = 0 if rng.random() < 0.6 else 1
        stat = rng.choice((0, 1, 2, 3, 3, 1)) if rng.random() < 0.97 else rng.randrange(4, 16)
        amount = rng.choice((1, 1, 2, 5, 32, rng.randrange(1, 101)))
        quarters = [rng.choice((0, 4, 6, 8, 12, rng.randrange(256))) for _ in range(3)]
        bases = [rng.randrange(10, 36) for _ in range(4)]
        stats = []
        for base in bases:
            pick = rng.random()
            stats.append(base if pick < 0.35 else base + rng.randrange(1, 300) if pick < 0.9 else rng.randrange(0, base))
        points = rng.choice((0, 1, 5, rng.randrange(0, 600)))
        pools = [pool(rng, rng.randrange(1, 4000)) for _ in range(3)]
        row = [op, stat, amount, *quarters, *bases, *stats, points] + [value for three in pools for value in three]
        print(case, *row, sep="\t")


class Game:
    def __init__(self):
        e = self.e = emu.Emu()
        self.unit = e.alloc(0x100)
        self.row = e.alloc(0xC4)
        self.packet = e.alloc(0x10)
        tables = e.alloc(0x1000)
        e.w32(tables + 0xBC4, self.row)
        e.w32(tables + 0xBC8, 1)
        e.w32(TABLES, tables)
        e.w32(self.unit, 0)                               # a player
        e.w32(self.unit + 4, 0)                           # class 0: the table's one row
        self.base, self.gear = {}, {}

        def add(h):
            if h.arg(2):
                self.base[h.arg(1)] = s32(self.base.get(h.arg(1), 0) + h.arg(2))
            return 0

        def put(h):
            self.base[h.arg(1)] = s32(h.arg(2))
            return 0
        e.hook(ADD, add, 4)
        e.hook(SET, put, 4)
        e.hook(BASE, lambda h: self.base.get(h.arg(1), 0) & 0xFFFFFFFF, 3)
        e.hook(TOTAL, lambda h: (self.base.get(h.arg(1), 0) + self.gear.get(h.arg(1), 0)) & 0xFFFFFFFF, 3)
        e.hook(REFRESH, lambda h: 0, 1)

    def run(self, case):
        e = self.e
        e.mu.mem_write(self.row + 0x30, bytes((case["bstr"], case["bdex"], case["bene"], case["bvit"])))
        e.mu.mem_write(self.row + 0x46, bytes((case["lq"], case["sq"], case["mq"])))
        self.base = {0: case["str"], 1: case["ene"], 2: case["dex"], 3: case["vit"], 4: case["pts"],
                     6: case["life"], 7: case["maxlife"], 8: case["mana"], 9: case["maxmana"], 10: case["stam"], 11: case["maxstam"]}
        self.gear = {7: case["glife"], 9: case["gmana"], 11: case["gstam"]}
        if case["op"] == 0:
            e.mu.mem_write(self.packet, struct.pack("<BBB", 0x3A, case["stat"], case["count"] - 1))
            e.call(HANDLER, self.packet, 3, edx=self.unit, limit=LIMIT)
        else:
            e.call(RESET, edx=self.unit, limit=LIMIT)
        total = lambda stat: self.base.get(stat, 0) + self.gear.get(stat, 0)
        return [self.base[0], self.base[1], self.base[2], self.base[3], self.base[4],
                self.base[6], total(7), self.base[8], total(9), self.base[10], total(11)]


def game(path):
    g = Game()
    for line in open(path):
        if not line.strip():
            continue
        numbers = list(map(int, line.split()))
        case = dict(zip(FIELDS, numbers[1:]))
        print(*numbers, *g.run(case), sep="\t")


def inc(path):
    lines = [line.split() for line in open(path) if line.strip()]
    print(f"// Stock game.exe 1.14d, FUN_0054bd10 (spend) and FUN_00570c80 (reset); generated by tools/emu/stat_point_pools.py (gen {len(lines)} 1, then game, then inc).")
    print("// " + " ".join(FIELDS) + ", then str ene dex vit pts life maxlife mana maxmana stam maxstam after (maxima as totals)")
    for fields in lines:
        print("    { { " + ", ".join(fields[1:25]) + " }, { " + ", ".join(fields[25:]) + " } },")


if __name__ == "__main__":
    if len(sys.argv) == 4 and sys.argv[1] == "gen":
        gen(int(sys.argv[2]), int(sys.argv[3]))
    elif len(sys.argv) == 3 and sys.argv[1] == "game":
        game(sys.argv[2])
    elif len(sys.argv) == 3 and sys.argv[1] == "inc":
        inc(sys.argv[2])
    else:
        sys.exit(__doc__)
