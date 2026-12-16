# SPDX-License-Identifier: GPL-3.0-or-later
"""Whom a Cursed boss's hit hook (MonUMod 7's event 3, FUN_005a2530) curses in stock game.exe 1.14d: Amplify Damage
round the boss's target (FUN_0056d2c0), whatever unit was struck, by whole subtiles.

    export D2_MPQ_DIR=/path/to/data                                  # its bin/game.exe
    uv run python cursed_hit.py gen 20000 1 > cases.txt              # `low high mlvl radius struck target n (type x y alive) x n`
    uv run python cursed_hit.py game < cases.txt > game.txt          # each case and `| low lvl i j ..`
    ../../build/tests/test_cursed_hit --cursed-hit < cases.txt > d2d.txt
    uv run python cursed_hit.py compare game.txt d2d.txt             # `N cases, M differ`; exit 1 on a difference
    uv run python cursed_hit.py inc 150 1 > ../../tests/cursed_hit_cases.inc   # game.exe's answers, frozen for CI

A case: the boss's unit seed (+0x20 low, +0x24 high), its level (stat 12), what Amplify Damage's aurarangecalc gives
(row 0x42's +0x64, FUN_00646ca0; FUN_005a2530 holds it to 1..40 at 0x5a25b2..0x5a25bc), the index of the unit struck,
the index of the boss's target (its path +0x58, FUN_00553540: the struck unit for a melee hit, any unit, dead too, for
a missile's: FUN_005ad730 hands FUN_0057c6c0 the missile's owner, 0x5ad8c6, whose hook runs at 0x57c83f) and n units, each a player (type 0) or a monster on the player's side (type 1: the merc, a pet) at x, y in 16.16
subtiles (path +0 / +4: the fraction in the low word, the subtile in the high), alive (mode 1) or dead (a player's
mode 0x11, a monster's 0xc). The unit struck is alive. Each line: the case, then the boss's seed low after the hook,
the level of the curse put (`-` none) and the units it was put on, by index, ascending.
FUN_005a2530 (ECX game, EDX boss, stack umod 7 and the unique flag 1; `ret 8`) runs for real: the seed draw (& 3, 0:
nothing), the level (stat 12 / 5 + 1, at least 1), the radius, FUN_0056dbc0(game, 3; boss, level, radius,
FUN_005a23d0). FUN_0056dbc0 runs for real: the centre FUN_0056d2c0(boss) (its target's path +2 / +6, the whole
subtiles), the unit finder FUN_0065a950 / FUN_0065ac70 / FUN_0065aa00 with its own room test FUN_0065a6b0 (the room's
rect, FUN_00619730), its unit test FUN_0065aa40 (dx^2 + dy^2 <= r^2 on whole subtiles, 0x65aadd; a player needs
mask 1 and a mode not 0 / 0x11, a monster mask 2 and a mode not 0 / 0xc), then FUN_005a23d0 on each unit found, which
builds Amplify Damage's record and asks FUN_0056e970 to put it.
Hooked (inputs): FUN_00553540 (the boss's target: the case's target unit), FUN_00625480 (stat 12: the
case's level), FUN_00646ca0 (the radius at +0x64; 0 for the record's length and value), FUN_00620bb0 and FUN_00463740
(one room of 500 x 500 subtiles holds every unit), FUN_00619790 (that room alone), FUN_00554200 (every unit an enemy
of the boss), FUN_0056e970 (the put: records the record's +4 unit and +0xc level; returns 0, so no stats are set),
FUN_0040b430 / FUN_0040b480 / FUN_0040b4b0 (the finder list's memory). The Skills table is a fake one behind
game.exe's pointer at 0x744304.
d2d's side: ai.cpp cursed_hit on a unique Cursed boss with Skills row 66's aurarange a constant, one Foe a unit, the
target its Monster::chase.
"""
import random
import sys

import emu

USAGE = "usage: cursed_hit.py gen N SEED | game < CASES | compare GAME D2D | inc N SEED"
GLOBAL, AMPLIFY, ROW = 0x744304, 0x42, 0x23C
RANGE_CALC, LEN_CALC, VALUE_CALC = 0x6464, 0x6060, 0x6868   # row +0x64 / +0x60 / +0x68: told apart by the hook
SPAN = 500                               # the test's level: 100 x 100 tiles, 500 x 500 subtiles
MAX_UNITS = 8
PLAYER, MONSTER = 0, 1
DEAD_MODES = {PLAYER: (0x11, 0), MONSTER: (0xC, 0)}


def cases(count, seed):
    """Case lines: the target away from the level's edge, the rest about it, many within a subtile of the radius; the
    unit struck the target (a melee hit) or another live one (a missile's)."""
    rng = random.Random(seed)
    for _ in range(count):
        radius = rng.choice((rng.randint(-3, 45), rng.randint(1, 12), rng.randint(1, 40)))
        n = rng.randint(1, MAX_UNITS)
        target = rng.randrange(n)
        struck = target if rng.random() < 0.4 else rng.randrange(n)
        sx, sy = rng.randint(150, 350), rng.randint(150, 350)
        reach = min(max(radius, 1), 40)
        units = []
        for k in range(n):
            if k == target:
                x, y = sx, sy
            elif rng.random() < 0.6:                           # about the radius's edge
                dx = rng.randint(-reach - 1, reach + 1)
                rest = max(reach * reach - dx * dx, 0)
                dy = int(rest ** 0.5) + rng.choice((-1, 0, 0, 1))
                x, y = sx + dx, sy + dy * rng.choice((-1, 1))
            else:
                x, y = sx + rng.randint(-45, 45), sy + rng.randint(-45, 45)
            raw_x, raw_y = (x << 16) | rng.randrange(0x10000), (y << 16) | rng.randrange(0x10000)
            alive = 1 if k == struck else int(rng.random() < 0.85)     # a dead target too: FUN_00553490 drops only one not found, or an item
            units.append((rng.choice((PLAYER, MONSTER)), raw_x, raw_y, alive))
        low, high = rng.getrandbits(32), rng.choice((666, rng.getrandbits(32)))
        yield " ".join(map(str, (low, high, rng.randint(0, 110), radius, struck, target, n, *(v for unit in units for v in unit))))


def gen(count, seed):
    for line in cases(count, seed):
        print(line)


class Rig:
    """game.exe with the hook's inputs hooked once; one room holding every unit."""

    def __init__(self):
        """Load the exe and the fake Skills table, and hook the inputs."""
        self.e = e = emu.Emu()
        self.game, self.boss, self.room, self.list = (e.alloc(0x200) for _ in range(4))
        table = e.alloc(0x1000)
        rows = e.alloc(ROW * (AMPLIFY + 1))
        e.w32(GLOBAL, table)
        e.w32(table + 0xB98, rows)
        e.w32(table + 0xBA0, AMPLIFY + 1)
        e.w32(table + 0xC4, 200)                 # states
        e.w32(table + 0xBD4, 400)                # ItemStatCost rows
        row = rows + AMPLIFY * ROW
        e.mu.mem_write(row + 0x54, (17).to_bytes(2, "little"))
        e.mu.mem_write(row + 0x82, (9).to_bytes(2, "little"))
        for at, calc in ((0x60, LEN_CALC), (0x64, RANGE_CALC), (0x68, VALUE_CALC)):
            e.w32(row + at, calc)
        e.w32(self.game + 0x1C, 0x1234)          # the finder's memory pool
        e.w32(self.boss, 1)                      # a monster
        for k, v in enumerate((0, 0, SPAN, SPAN)):   # the room's rect (+0x4c: x, y, width, height; FUN_00619730)
            e.w32(self.room + 0x4C + 4 * k, v)
        e.w32(self.list, self.room)
        self.units = [(e.alloc(0x100), e.alloc(0x40)) for _ in range(MAX_UNITS)]
        self.case, self.puts, self.live = {}, [], 0
        hooks = ((0x553540, self.target, 2), (0x625480, self.stat, 3), (0x646CA0, self.calc, 4),
                 (0x620BB0, self.room_of, 1), (0x463740, self.room_at, 1), (0x619790, self.near, 3),
                 (0x554200, self.enemy, 1), (0x56E970, self.put, 0),
                 (0x40B430, self.allocate, 3), (0x40B480, self.free, 3), (0x40B4B0, self.grow, 4))
        for addr, fn, nstack in hooks:
            e.hook(addr, fn, nstack)

    def reg(self, name):
        """A register's value now."""
        return self.e.mu.reg_read(getattr(emu, "UC_X86_REG_" + name))

    def target(self, e):
        """FUN_00553540(game, boss): its target, the case's."""
        assert e.arg(0) == self.game and e.arg(1) == self.boss
        return self.units[self.case["target"]][0]

    def stat(self, e):
        """FUN_00625480(boss, 12, 0): its level."""
        assert e.arg(0) == self.boss and e.arg(1) == 0xC and e.arg(2) == 0
        return self.case["mlvl"]

    def calc(self, e):
        """FUN_00646ca0(boss, calc, 0x42, level): the case's radius for +0x64, else 0."""
        assert e.arg(0) == self.boss and e.arg(2) == AMPLIFY, (hex(e.arg(0)), e.arg(2))
        return self.case["radius"] & 0xFFFFFFFF if e.arg(1) == RANGE_CALC else 0

    def room_of(self, e):
        """FUN_00620bb0(boss): its room."""
        assert e.arg(0) == self.boss
        return self.room

    def room_at(self, e):
        """FUN_00463740(ECX room, EDX x, y): the room at the centre, which must be the target's subtile."""
        sx, sy = self.case["units"][self.case["target"]][1:3]
        assert self.reg("ECX") == self.room and self.reg("EDX") == sx >> 16 and e.arg(0) == sy >> 16
        return self.room

    def near(self, e):
        """FUN_00619790(room, &list, &count): that room alone."""
        assert e.arg(0) == self.room
        e.w32(e.arg(1), self.list)
        e.w32(e.arg(2), 1)
        return 1

    def enemy(self, e):
        """FUN_00554200(ECX game, EDX boss, unit): every unit of the cases is the boss's enemy."""
        assert self.reg("EDX") == self.boss and e.arg(0) in self.kind, hex(e.arg(0))
        return 1

    def put(self, e):
        """FUN_0056e970(ECX record): the put; records +4 (the unit) and +0xc (the level), sets nothing."""
        record = self.reg("ECX")
        assert e.r32(record) == self.boss and e.r32(record + 8) == AMPLIFY
        self.puts.append((e.r32(record + 4), e.r32(record + 0xC)))
        return 0

    def allocate(self, e):
        """FUN_0040b430(ECX pool, EDX size, ...): the finder's list."""
        self.live += 1
        return e.alloc(self.reg("EDX"))

    def free(self, e):
        """FUN_0040b480(ECX pool, EDX block, ...)."""
        self.live -= 1
        return 0

    def grow(self, e):
        """FUN_0040b4b0: never reached with 8 units (the list starts at 15)."""
        raise AssertionError("the finder's list grew")

    def run(self, case):
        """FUN_005a2530 on one case: (seed low after, level put or None, sorted indices put on)."""
        e = self.e
        self.case, self.puts, self.kind = case, [], {}
        e.w32(self.boss + 0x20, case["low"])
        e.w32(self.boss + 0x24, case["high"])
        head = 0
        for k, (kind, raw_x, raw_y, alive) in enumerate(case["units"]):   # each filed as the room list's new head
            unit, path = self.units[k]
            e.mu.mem_write(unit, bytes(0x100))
            e.w32(unit, kind)
            e.w32(unit + 0x10, 1 if alive else DEAD_MODES[kind][k % 2])
            e.w32(unit + 0x2C, path)
            e.w32(unit + 0xE8, head)
            e.w32(path, raw_x)                   # +0 fraction, +2 subtile (FUN_006488c0)
            e.w32(path + 4, raw_y)               # +4 fraction, +6 subtile (FUN_00648900)
            self.kind[unit] = kind
            head = unit
        e.w32(self.room + 0x74, head)
        e.call(0x5A2530, 7, 1, ecx=self.game, edx=self.boss, limit=200000)
        assert self.live == 0, self.live
        index = {unit: k for k, (unit, _) in enumerate(self.units[:len(case["units"])])}
        levels = {level for _, level in self.puts}
        assert len(levels) <= 1 and len({unit for unit, _ in self.puts}) == len(self.puts)
        return e.r32(self.boss + 0x20), (levels.pop() if levels else None), sorted(index[unit] for unit, _ in self.puts)


def parse(line):
    """A case line's fields, or None when malformed."""
    try:
        v = [int(x) for x in line.split()]
    except ValueError:
        return None
    if len(v) < 7 or not 1 <= v[6] <= MAX_UNITS or len(v) != 7 + 4 * v[6] or not 0 <= v[4] < v[6] or not 0 <= v[5] < v[6]:
        return None
    if not (0 <= v[0] < 1 << 32 and 0 <= v[1] < 1 << 32 and 0 <= v[2] <= 1000 and -1000 <= v[3] <= 1000):
        return None
    units = [tuple(v[7 + 4 * k:11 + 4 * k]) for k in range(v[6])]
    if any(kind not in (PLAYER, MONSTER) or alive not in (0, 1) or not all(0 <= c < SPAN << 16 for c in (x, y))
           for kind, x, y, alive in units) or not units[v[4]][3]:
        return None
    return {"low": v[0], "high": v[1], "mlvl": v[2], "radius": v[3], "struck": v[4], "target": v[5], "units": units}


def game():
    """Each case of stdin with whom game.exe's hook curses."""
    rig = Rig()
    for line in sys.stdin:
        if not line.strip():
            continue
        case = parse(line)
        if case is None:
            sys.exit(f"bad case: {line.strip()}")
        low, level, put = rig.run(case)
        print(line.strip(), "|", low, level if level is not None else "-", *put)


def inc(count, seed):
    """tests/cursed_hit_cases.inc: each case with game.exe's answer, as the test's initializers."""
    print("// Stock game.exe 1.14d, FUN_005a2530 -> FUN_0056dbc0 -> FUN_0065aa40; generated by tools/emu/cursed_hit.py inc.\n"
          "// low, high, mlvl, radius, struck, target, { {x, y, alive} ... } (16.16 subtiles), the seed's low after, the level put (-1 none),"
          " the indices put on as a bit mask")
    rig = Rig()
    for line in cases(count, seed):
        case = parse(line)
        low, level, put = rig.run(case)
        units = ", ".join(f"{{ {x}u, {y}u, {'true' if alive else 'false'} }}" for _, x, y, alive in case["units"])
        print(f"    {{ {case['low']}u, {case['high']}u, {case['mlvl']}, {case['radius']}, {case['struck']}, {case['target']}, {{ {units} }},"
              f" {low}u, {-1 if level is None else level}, {sum(1 << k for k in put)} }},")


def compare(game_path, d2d_path):
    """Line-for-line: `N cases, M differ`; exit 1 on a difference or a bad input."""
    def read(path):
        records = []
        for number, line in enumerate(open(path), 1):
            if not line.strip():
                continue
            case, sep, after = line.strip().partition(" | ")
            parsed = parse(case)
            fields = after.split()
            if not sep or parsed is None or len(fields) < 2 or not fields[0].isdigit() or not all(
                    f.isdigit() and int(f) < len(parsed["units"]) for f in fields[2:]) or not (
                    fields[1] == "-" and len(fields) == 2 or fields[1].isdigit()):
                sys.exit(f"bad record, {path}:{number}: {line.strip()}")
            records.append(line.strip())
        return records
    ours, theirs = read(game_path), read(d2d_path)
    if not ours or len(ours) != len(theirs):
        sys.exit(f"bad input: {len(ours)} game lines, {len(theirs)} d2d lines")
    differ = [(a, b) for a, b in zip(ours, theirs) if a != b]
    for a, b in differ[:10]:
        print(f"game {a}\nd2d  {b}")
    print(f"{len(ours)} cases, {len(differ)} differ")
    sys.exit(1 if differ else 0)


if __name__ == "__main__":
    if len(sys.argv) == 4 and sys.argv[1] == "gen":
        gen(int(sys.argv[2]), int(sys.argv[3]))
    elif len(sys.argv) == 2 and sys.argv[1] == "game":
        game()
    elif len(sys.argv) == 4 and sys.argv[1] == "inc":
        inc(int(sys.argv[2]), int(sys.argv[3]))
    elif len(sys.argv) == 4 and sys.argv[1] == "compare":
        compare(sys.argv[2], sys.argv[3])
    else:
        sys.exit(USAGE)
