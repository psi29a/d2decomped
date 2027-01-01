# SPDX-License-Identifier: GPL-3.0-or-later
"""Whom a Cursed boss's hit hook (MonUMod 7's event 3, FUN_005a2530) curses in stock game.exe 1.14d: Amplify Damage
round the boss's target (FUN_0056d2c0), whatever unit was struck, by whole subtiles, on the units FUN_00554200 calls its
enemies: each monster judged by its owner, so never a minion of the boss's own, whatever its alignment, and a minion of
another unique by that unique's side.

    export D2_MPQ_DIR=/path/to/data                                  # its bin/game.exe
    set -o pipefail   # a failed step stops the chain: no compare of partial outputs
    uv run python cursed_hit.py gen 20000 1 > cases.txt &&           # `low high mlvl radius struck target n (kind owned x y alive) x n`
    uv run python cursed_hit.py game < cases.txt > game.txt &&       # each case and `| low lvl i j ..`
    ../../build/tests/test_cursed_hit --cursed-hit < cases.txt | grep ' | ' > d2d.txt &&
    uv run python cursed_hit.py compare game.txt d2d.txt             # `N cases, M differ`; exit 1 on a difference or a bad input
    inc=../../tests/cursed_hit_cases.inc   # game.exe's answers, frozen for CI; the tracked file replaced only on success
    uv run python cursed_hit.py inc 150 1 > "$inc.tmp" && mv "$inc.tmp" "$inc" || rm -f "$inc.tmp"

A case: the boss's unit seed (+0x20 low, +0x24 high), its level (stat 12), what Amplify Damage's aurarangecalc gives
(row 0x42's +0x64, FUN_00646ca0; FUN_005a2530 holds it to 1..40 at 0x5a25b2..0x5a25bc), the index of the unit struck,
the index of the boss's target (its path +0x58, FUN_00553540: the struck unit for a melee hit, any unit, dead too, for
a missile's: FUN_005ad730 hands FUN_0057c6c0 the missile's owner, 0x5ad8c6, whose hook runs at 0x57c83f) and n units.
Each unit is of a kind: 0 a player (type 0, alignment 2), 1 a monster on the player's side (type 1: the merc, a pet,
alignment 2; owned by the case's first player when there is one: AI control +0x28 game, +0x2c its id, +0x30 type 0),
2 / 3 / 4 a monster of alignment 0 / 1 / 2 (the boss's kin, a confused or attracted one, a converted one), 5 the boss
itself (at most one, alive, never the target or the unit struck). `owned` 1 makes a kind 2..4 monster the boss's minion:
its AI control names the boss (type 1, the boss's id), as FUN_005a0c00 (0x5a0ca6) and FUN_005b24e0 attach a unique's
or superunique's own; 2 + j one of another unit j before it in the case (a kind 2..4 monster: another unique's minion, or
one of its minion's own, the chain FUN_00554200 follows to its end); 0 for every other kind. Each at x, y in 16.16 subtiles (path +0 / +4: the fraction in the low
word, the subtile in the high), alive (mode 1) or dead (a player's mode 0x11, a monster's 0xc). The unit struck is
alive. The boss is evil (alignment 0: a unique or superunique is never confused, converted or attracted, FUN_005dd480)
and its own AI control names itself, as FUN_005a09e0 (0x5a0b9b) attaches each unit it makes.
Each line: the case, then the boss's seed low after the hook, the level of the curse put (`-` none) and the units it
was put on, by index, ascending.
FUN_005a2530 (ECX game, EDX boss, stack umod 7 and the unique flag 1; `ret 8`) runs for real: the seed draw (& 3, 0:
nothing), the level (stat 12 / 5 + 1, at least 1), the radius, FUN_0056dbc0(game, 3; boss, level, radius,
FUN_005a23d0). FUN_0056dbc0 runs for real: the centre FUN_0056d2c0(boss) (its target's path +2 / +6, the whole
subtiles), the unit finder FUN_0065a950 / FUN_0065ac70 / FUN_0065aa00 with its own room test FUN_0065a6b0 (the room's
rect, FUN_00619730), its unit test FUN_0065aa40 (dx^2 + dy^2 <= r^2 on whole subtiles, 0x65aadd; a player needs
mask 1 and a mode not 0 / 0x11, a monster mask 2 and a mode not 0 / 0xc, the boss not skipped: mask bit 4 clear,
0x65ab4b), then FUN_005a23d0 on each unit found: FUN_00554200 for real (the boss traded once for its owner, each
monster found for its owner while it has one other than itself, FUN_0058f0d0 for real: data +0x14, AI control
+0x28; the same unit no enemy, 0x55426c; else not FUN_00650d70's friends, for real), and for an enemy Amplify
Damage's record to FUN_0056e970.
Hooked (inputs): FUN_00553540 (the boss's target: the case's target unit), FUN_00625480 (stat 12: the
case's level), FUN_00646ca0 (the radius at +0x64; 0 for the record's length and value), FUN_00620bb0 and FUN_00463740
(one room of 500 x 500 subtiles holds every unit), FUN_00619790 (that room alone), FUN_006259b0 (a unit's alignment:
its kind's, the boss's 0), FUN_00552f60 (the owner's lookup by type and id: the case's first player, the boss or a case monster by its index),
FUN_0055b300 (two players' hostility: never reached, the boss being a monster), FUN_0056e970 (the put: records the
record's +4 unit and +0xc level; returns 0, so no stats are set), FUN_0040b430 / FUN_0040b480 / FUN_0040b4b0 (the
finder list's memory). The Skills table is a fake one behind game.exe's pointer at 0x744304.
d2d's side: ai.cpp cursed_hit on a unique Cursed boss with Skills row 66's aurarange a constant, one Foe a unit (a
monster's with its Monster, an owned one's Monster::party_owner the boss's id or its owner's, those Monsters the pack
the hook looks owners up in; the boss's its own), the target its Monster::chase.
"""
# gaps-runs: 00554200, 0056d2c0, 0056dbc0, 0058f0d0, 005a23d0, 005a2530, 00619730, 00650d70, 0065a6b0, 0065a950, 0065aa00, 0065aa40
# gaps-runs: 0065ac70
import random
import re
import sys

import emu

USAGE = "usage: cursed_hit.py gen N SEED | game < CASES | compare GAME D2D | inc N SEED"
GLOBAL, AMPLIFY, ROW = 0x744304, 0x42, 0x23C
RANGE_CALC, LEN_CALC, VALUE_CALC = 0x6464, 0x6060, 0x6868   # row +0x64 / +0x60 / +0x68: told apart by the hook
SPAN = 500                               # the test's level: 100 x 100 tiles, 500 x 500 subtiles
MAX_UNITS = 8
PLAYER, MONSTER = 0, 1
SIDE, KIN, NEUTRAL, CONVERTED, BOSS = 1, 2, 3, 4, 5      # the kinds past a player's (0)
OWNABLE = (KIN, NEUTRAL, CONVERTED)
ALIGN = {PLAYER: 2, SIDE: 2, KIN: 0, NEUTRAL: 1, CONVERTED: 2}
DEAD_MODES = {PLAYER: (0x11, 0), MONSTER: (0xC, 0)}
BOSS_ID = 0x100                          # the boss's unit id (+0xc); the others' are their indices


def cases(count, seed):
    """Case lines: the target away from the level's edge, the rest about it, many within a subtile of the radius; the
    unit struck the target (a melee hit) or another live one (a missile's); the boss itself among them more often than
    not, near the target; a monster now and then the boss's minion."""
    rng = random.Random(seed)
    for _ in range(count):
        radius = rng.choice((rng.randint(-3, 45), rng.randint(1, 12), rng.randint(1, 40)))
        boss_in = rng.random() < 0.6
        n = rng.randint(1, MAX_UNITS - boss_in)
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
            kind = rng.choice((PLAYER, SIDE, KIN, NEUTRAL, CONVERTED))
            owned = 0
            if kind in OWNABLE and rng.random() < 0.5:                 # the boss's minion, or another unit's (an earlier monster's)
                others = [j for j, unit in enumerate(units) if unit[0] in OWNABLE]
                owned = 2 + rng.choice(others) if others and rng.random() < 0.6 else 1
            units.append((kind, owned, raw_x, raw_y, alive))
        if boss_in:                                            # beside its target (a melee swing), or anywhere (a shot)
            near = rng.random() < 0.7
            x, y = (sx + rng.randint(-3, 3), sy + rng.randint(-3, 3)) if near else (sx + rng.randint(-45, 45), sy + rng.randint(-45, 45))
            at = rng.randint(0, n)
            units.insert(at, (BOSS, 0, (x << 16) | rng.randrange(0x10000), (y << 16) | rng.randrange(0x10000), 1))
            target, struck = target + (target >= at), struck + (struck >= at)
            units = [(kind, owned + 1 if owned >= 2 + at else owned, *rest) for kind, owned, *rest in units]   # an owner's index shifts
        low, high = rng.getrandbits(32), rng.choice((666, rng.getrandbits(32)))
        yield " ".join(map(str, (low, high, rng.randint(0, 110), radius, struck, target, len(units),
                                 *(v for unit in units for v in unit))))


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
        # Each unit with its path, and a monster's data and AI control (data +0x28; control +0x28 game, +0x2c owner
        # id, +0x30 owner type: FUN_0058f030's).
        self.units = [(e.alloc(0x100), e.alloc(0x40)) for _ in range(MAX_UNITS)]
        self.controls = [(e.alloc(0x40), e.alloc(0x40)) for _ in range(MAX_UNITS)]
        self.boss_path = e.alloc(0x40)
        self.boss_data, self.boss_control = e.alloc(0x40), e.alloc(0x40)
        self.case, self.puts, self.live, self.align, self.ids, self.placed = {}, [], 0, {}, {}, []
        hooks = ((0x553540, self.target, 2), (0x625480, self.stat, 3), (0x646CA0, self.calc, 4),
                 (0x620BB0, self.room_of, 1), (0x463740, self.room_at, 1), (0x619790, self.near, 3),
                 (0x6259B0, self.alignment, 1), (0x552F60, self.owner, 1), (0x55B300, self.players, 1), (0x56E970, self.put, 0),
                 (0x40B430, self.allocate, 3), (0x40B480, self.free, 3), (0x40B4B0, self.grow, 4))
        for addr, fn, nstack in hooks:
            e.hook(addr, fn, nstack)

    def reg(self, name):
        """A register's value now."""
        return self.e.mu.reg_read(getattr(emu, "UC_X86_REG_" + name))

    def target(self, e):
        """FUN_00553540(game, boss): its target, the case's."""
        assert e.arg(0) == self.game and e.arg(1) == self.boss
        return self.placed[self.case["target"]]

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
        sx, sy = self.case["units"][self.case["target"]][2:4]
        assert self.reg("ECX") == self.room and self.reg("EDX") == sx >> 16 and e.arg(0) == sy >> 16
        return self.room

    def near(self, e):
        """FUN_00619790(room, &list, &count): that room alone."""
        assert e.arg(0) == self.room
        e.w32(e.arg(1), self.list)
        e.w32(e.arg(2), 1)
        return 1

    def alignment(self, e):
        """FUN_006259b0(unit): the alignment of the unit's kind, the boss's 0."""
        unit = e.arg(0)
        assert unit in self.align, hex(unit)
        return self.align[unit]

    def owner(self, e):
        """FUN_00552f60(ECX game, EDX type, id): the unit of that type and id, the case's first player or the boss."""
        assert self.reg("ECX") == self.game
        unit = self.ids.get((self.reg("EDX"), e.arg(0)))
        assert unit is not None, (self.reg("EDX"), e.arg(0))
        return unit

    def players(self, e):
        """FUN_0055b300: two players' hostility; the boss is a monster, so never."""
        raise AssertionError("FUN_00554200 compared two players")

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

    def attach(self, data, control, owner_type, owner_id):
        """A monster's data and AI control naming its owner (FUN_0058f030's fields), or none (owner_id None)."""
        e = self.e
        e.mu.mem_write(data, bytes(0x40))
        e.mu.mem_write(control, bytes(0x40))
        e.w32(data + 0x28, control)
        if owner_id is not None:
            e.w32(control + 0x28, self.game)
            e.w32(control + 0x2C, owner_id)
            e.w32(control + 0x30, owner_type)

    def run(self, case):
        """FUN_005a2530 on one case: (seed low after, level put or None, sorted indices put on)."""
        e = self.e
        units = case["units"]
        players = [k for k, unit in enumerate(units) if unit[0] == PLAYER]
        self.case, self.puts, self.align = case, [], {self.boss: 0}
        self.placed = [self.boss if unit[0] == BOSS else self.units[k][0] for k, unit in enumerate(units)]
        self.ids = {(MONSTER, BOSS_ID): self.boss}
        for k, unit in enumerate(units):                      # a monster's unit id is its index
            if unit[0] in OWNABLE:
                self.ids[(MONSTER, k)] = self.placed[k]
        if players:
            self.ids[(PLAYER, players[0])] = self.placed[players[0]]
        e.w32(self.boss + 0x0C, BOSS_ID)
        e.w32(self.boss + 0x20, case["low"])
        e.w32(self.boss + 0x24, case["high"])
        for at in (0x10, 0x2C, 0xE8):                         # out of the room unless the case has it
            e.w32(self.boss + at, 0)
        e.w32(self.boss + 0x14, self.boss_data)
        self.attach(self.boss_data, self.boss_control, MONSTER, BOSS_ID)   # its own owner (FUN_005a09e0 0x5a0b9b)
        head = 0
        for k, (kind, owned, raw_x, raw_y, alive) in enumerate(units):   # each filed as the room list's new head
            unit = self.placed[k]
            path = self.boss_path if kind == BOSS else self.units[k][1]
            utype = PLAYER if kind == PLAYER else MONSTER
            if kind != BOSS:
                e.mu.mem_write(unit, bytes(0x100))
                e.w32(unit, utype)
                e.w32(unit + 0x0C, k)
                self.align[unit] = ALIGN[kind]
                if utype == MONSTER:
                    data, control = self.controls[k]
                    e.w32(unit + 0x14, data)
                    owner = ((MONSTER, BOSS_ID) if owned == 1 else (MONSTER, owned - 2) if owned else
                             (PLAYER, players[0]) if kind == SIDE and players else (0, None))
                    self.attach(data, control, *owner)
            e.w32(unit + 0x10, 1 if alive else DEAD_MODES[utype][k % 2])
            e.w32(unit + 0x2C, path)
            e.w32(unit + 0xE8, head)
            e.w32(path, raw_x)                   # +0 fraction, +2 subtile (FUN_006488c0)
            e.w32(path + 4, raw_y)               # +4 fraction, +6 subtile (FUN_00648900)
            head = unit
        e.w32(self.room + 0x74, head)
        e.call(0x5A2530, 7, 1, ecx=self.game, edx=self.boss, limit=200000)
        assert self.live == 0, self.live
        index = {unit: k for k, unit in enumerate(self.placed)}
        levels = {level for _, level in self.puts}
        assert len(levels) <= 1 and len({unit for unit, _ in self.puts}) == len(self.puts)
        return e.r32(self.boss + 0x20), (levels.pop() if levels else None), sorted(index[unit] for unit, _ in self.puts)


def parse(line):
    """A case line's fields, or None when malformed (as test_cursed_hit --cursed-hit refuses it)."""
    fields = line.split()
    if not all(re.fullmatch(r"[-+]?[0-9]+", f) for f in fields):   # whole decimal fields only, as a C++ stream reads them
        return None
    try:
        v = [int(x) for x in fields]
    except ValueError:   # a decimal beyond int's string limit
        return None
    if len(v) < 7 or not 1 <= v[6] <= MAX_UNITS or len(v) != 7 + 5 * v[6] or not 0 <= v[4] < v[6] or not 0 <= v[5] < v[6]:
        return None
    if not (0 <= v[0] < 1 << 32 and 0 <= v[1] < 1 << 32 and 0 <= v[2] <= 1000 and -1000 <= v[3] <= 1000):
        return None
    units = [tuple(v[7 + 5 * k:12 + 5 * k]) for k in range(v[6])]
    if any(not 0 <= kind <= BOSS or not 0 <= owned < 2 + k or (owned and kind not in OWNABLE) or alive not in (0, 1)
           or (owned >= 2 and units[owned - 2][0] not in OWNABLE)       # an owner is an earlier monster of kind 2..4
           or not all(0 <= c < SPAN << 16 for c in (x, y)) for k, (kind, owned, x, y, alive) in enumerate(units)) or not units[v[4]][4]:
        return None
    bosses = [k for k, unit in enumerate(units) if unit[0] == BOSS]
    if len(bosses) > 1 or any(not units[k][4] or k in (v[4], v[5]) for k in bosses):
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
    print("// Stock game.exe 1.14d, FUN_005a2530 -> FUN_0056dbc0 -> FUN_0065aa40 -> FUN_005a23d0 -> FUN_00554200;"
          f" generated by tools/emu/cursed_hit.py inc {count} {seed}.\n"
          "// low, high, mlvl, radius, struck, target, { {kind, owned, x, y, alive} ... } (16.16 subtiles), the seed's low after,"
          " the level put (-1 none), the indices put on as a bit mask")
    rig = Rig()
    for line in cases(count, seed):
        case = parse(line)
        low, level, put = rig.run(case)
        units = ", ".join(f"{{ {kind}, {owned}, {x}u, {y}u, {'true' if alive else 'false'} }}"
                          for kind, owned, x, y, alive in case["units"])
        print(f"    {{ {case['low']}u, {case['high']}u, {case['mlvl']}, {case['radius']}, {case['struck']}, {case['target']},"
              f" {{ {units} }}, {low}u, {-1 if level is None else level}, {sum(1 << k for k in put)} }},")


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
            if not sep or parsed is None or len(fields) < 2 or not fields[0].isdigit() or int(fields[0]) >= 1 << 32 or not all(
                    f.isdigit() and int(f) < len(parsed["units"]) for f in fields[2:]) or not (
                    fields[1] == "-" and len(fields) == 2 or fields[1].isdigit()) or fields[2:] != sorted(set(fields[2:]), key=int):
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
