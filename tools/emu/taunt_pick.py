# SPDX-License-Identifier: GPL-3.0-or-later
"""Which monster Taunt (srvdofunc 71, FUN_005d8570) takes in stock game.exe 1.14d: the unit cast at, else the
nearest within 20 subtiles of the caster.

    export D2_MPQ_DIR=/path/to/data                                  # its bin/game.exe
    uv run python taunt_pick.py gen 20000 1 > cases.txt              # `cx cy clicked n (x y kind) x n`, subtiles
    uv run python taunt_pick.py game < cases.txt > game.txt          # each case and `| i j` (taunted, leader cleared; `-` none)
    ../../build/tests/test_taunt_pick --taunt-pick < cases.txt > d2d.txt
    uv run python taunt_pick.py compare game.txt d2d.txt             # `N cases, M differ`; exit 1 on a difference

A case: the caster (a player) at subtile (cx, cy), the unit it cast at (`clicked`, an index, -1 none) and n monsters
in the caster's room at their subtiles (each coordinate 0..499, the test's level), each of a kind: 0 one Taunt takes
(an enemy, alive, its think swappable), 1 an ally (a converted monster: the same side as the caster), 2 a champion
(its think not swappable), 3 a corpse, 4 a neutral one (confused or attracted: alignment 1, still everyone's enemy,
FUN_00650d70 (a neutral unit refused at 0x650daa / 0x650dbb: nobody's friend); FUN_005c35c0 refuses its put at 0x5c35e4..0x5c35ec, Taunt's record +8 being 1, 0x5d8655).
FUN_005d8570 (ECX game, EDX caster, stack skill id and level; `ret 8`) runs for real up to its leader clear: its target
FUN_00553540 when FUN_005d8510 and FUN_00554200 take it (0x5d85cf..0x5d85f3), else FUN_0056bbc0(game, caster, 0x14,
FUN_005d8510) at 0x5d8601: FUN_0056b7e0 round the caster (radius 20: dx^2 + dy^2 <= 400 on whole subtiles,
FUN_006492a0; filter 0x8783; the caster itself skipped) with the callback LAB_0056bb20, which keeps a unit
FUN_005d8510 takes when it is strictly nearer than the best so far (0x56bba0 `jge`), so the first of equals in the
walk's order. FUN_0056bbc0, FUN_0056b7e0, LAB_0056bb20, the room test FUN_0056b770 and FUN_006492a0 run for real.
The units are filed in the room as they came, each the list's new head (FUN_0064c2c0), so the walk takes the last
one of the case first. Each line: the case, then the unit Taunt's state is put on (FUN_005c35c0 called on it and
taking it) and the unit whose leader FUN_005dd330(unit, 0) clears at 0x5d8718 (after the put, its return unread),
each `-` for none (FUN_005d8570 returns before both).
Hooked (inputs, each answering from the unit's kind, not the claim): FUN_00553540 (the clicked unit), FUN_005d8510
(kind 0, 1 or 4: FUN_0056e2f0's swap test, alive, not a player's; no alignment read), FUN_00554200 (an enemy: not
kind 1), FUN_0056b3e0 (the walk's filter, asked with 0x8783 only: kind 0, 2 or 4; 0x8000 takes only an enemy,
FUN_00554200 at 0x56b5d4, the mode test refuses a corpse; its own oracle is aura_filter.py), the caster's room FUN_00620bb0, its spot FUN_0045adf0 / FUN_0045ae20, the near list
FUN_00619790 (that room alone), the room's rect FUN_00619730, the paths' FUN_006488c0 / FUN_00648900, the
state's length FUN_00646ca0, FUN_005c35c0 (the put: records the unit, asserts the record's +8 is 1, takes all but
kind 4), FUN_005b0d70 (the AI control's -666 marks, taunt_leader.py's), FUN_005dd330 (records the unit, stops). The Skills row is a fake table behind
game.exe's pointer at 0x744304 (+0x82 auratargetstate 5, +0x54 no aurastats).
d2d's side: Fight::spot with Taunt in a World, the player at the caster's subtile, the monsters in case order on
one room and the clicked one as attack_mon; the monster that holds Taunt's state after and the one whose leader is
gone (Monster::leader_lost).
"""
import random
import sys

import emu

USAGE = "usage: taunt_pick.py gen N SEED | game < CASES | compare GAME D2D"
GLOBAL, SKILL, ROW = 0x744304, 137, 0x23C
TAKEN, ALLY, CHAMPION, CORPSE, NEUTRAL = range(5)
SPAN = 500                               # the test's level: 100 x 100 tiles, 500 x 500 subtiles
FILTER = 0x8783                          # FUN_0056bbc0's walk filter (0x56bc4f)
RADIUS = 20                              # FUN_005d8570's (0x5d85fd)


def gen(count, seed):
    """Cases: the caster away from the level's edge, 1..8 monsters about it, often on the radius or at one distance."""
    rng = random.Random(seed)
    edges = ((20, 0), (0, -20), (12, 16), (-16, 12), (21, 0), (15, 14), (14, -15), (16, -13))
    for _ in range(count):
        cx, cy = rng.randint(150, 250), rng.randint(150, 250)
        n = rng.randint(1, 8)
        units = []
        for _ in range(n):
            shape = rng.random()
            if shape < 0.25:
                dx, dy = rng.choice(edges)
            elif shape < 0.45 and units:                         # one distance as a unit already there
                ox, oy = rng.choice(units)[:2]
                dx, dy = rng.choice(((oy - cy, ox - cx), (cx - ox, oy - cy), (ox - cx, cy - oy), (ox - cx, oy - cy)))
            else:
                dx, dy = rng.randint(-24, 24), rng.randint(-24, 24)
            kind = rng.choices((TAKEN, ALLY, CHAMPION, CORPSE, NEUTRAL), (50, 13, 13, 9, 15))[0]
            units.append((cx + dx, cy + dy, kind))
        clicked = rng.randrange(n) if rng.random() < 0.5 else -1
        print(cx, cy, clicked, n, *(v for unit in units for v in unit))


class Rig:
    """game.exe with Taunt's inputs hooked once; one room, the caster in it."""

    def __init__(self):
        """Load the exe and the fake Skills table, and hook the inputs."""
        self.e = e = emu.Emu()
        self.game, self.caster, self.cpath, self.room = (e.alloc(0x200) for _ in range(4))
        table = e.alloc(0x1000)
        rows = e.alloc(ROW * (SKILL + 1))
        e.w32(GLOBAL, table)
        e.w32(table + 0xB98, rows)
        e.w32(table + 0xBA0, SKILL + 1)
        e.w32(table + 0xC4, 100)                 # states
        e.w32(table + 0xBD4, 100)                # ItemStatCost rows
        row = rows + SKILL * ROW
        e.mu.mem_write(row + 0x82, (5).to_bytes(2, "little"))
        e.mu.mem_write(row + 0x54, (0xFFFF).to_bytes(2, "little"))
        e.w32(self.game + 0xA8, 1000)
        e.w32(self.caster, 0)                    # a player: a dynamic path
        e.w32(self.caster + 0x2C, self.cpath)
        self.rect = e.alloc(0x10)
        for k, v in enumerate((0, 0, 0x7FFF, 0x7FFF)):
            e.w32(self.rect + 4 * k, v)
        self.list = e.alloc(0x10)
        e.w32(self.list, self.room)
        self.units = [(e.alloc(0x100), e.alloc(0x40)) for _ in range(8)]
        self.case, self.kind, self.paths, self.picked, self.cleared = {}, {}, {}, None, None
        hooks = ((0x553540, self.clicked, 2), (0x5D8510, self.takes, 0), (0x554200, self.enemy, 1),
                 (0x56B3E0, self.filter, 1), (0x620BB0, lambda e: self.room, 1),
                 (0x45ADF0, lambda e: self.case["cx"], 0), (0x45AE20, lambda e: self.case["cy"], 0),
                 (0x619790, self.near, 3), (0x619730, lambda e: self.rect, 2),
                 (0x6488C0, lambda e: self.paths[e.arg(0)][0], 1), (0x648900, lambda e: self.paths[e.arg(0)][1], 1),
                 (0x646CA0, lambda e: 0, 4), (0x5C35C0, self.put, 0), (0x5B0D70, lambda e: 0, 2),
                 (0x5DD330, self.clear, 0))
        for addr, fn, nstack in hooks:
            e.hook(addr, fn, nstack)

    def reg(self, name):
        """A register's value now."""
        return self.e.mu.reg_read(getattr(emu, "UC_X86_REG_" + name))

    def clicked(self, e):
        """FUN_00553540(game, caster): the unit cast at, 0 none."""
        assert e.arg(1) == self.caster, hex(e.arg(1))
        return self.units[self.case["clicked"]][0] if self.case["clicked"] >= 0 else 0

    def takes(self, e):
        """FUN_005d8510(ECX game, EDX unit): a monster whose think Taunt may swap, alive, no player's."""
        return int(self.kind[self.reg("EDX")] in (TAKEN, ALLY, NEUTRAL))

    def enemy(self, e):
        """FUN_00554200(ECX game, EDX caster, the unit): the unit on another side."""
        assert self.reg("EDX") == self.caster
        return int(self.kind[e.arg(0)] != ALLY)

    def filter(self, e):
        """FUN_0056b3e0(ECX caster, EDX unit, flags): FUN_0056bbc0's 0x8783 only."""
        assert self.reg("ECX") == self.caster and e.arg(0) == FILTER, (hex(self.reg("ECX")), hex(e.arg(0)))
        return int(self.kind[self.reg("EDX")] in (TAKEN, CHAMPION, NEUTRAL))

    def near(self, e):
        """FUN_00619790(room, &list, &count): the caster's room alone."""
        assert e.arg(0) == self.room
        e.w32(e.arg(1), self.list)
        e.w32(e.arg(2), 1)
        return 1

    def put(self, e):
        """FUN_005c35c0(ECX unit, EDX record): the put, refused on a neutral unit (0x5c35e4, record +8 set)."""
        assert self.picked is None and e.r32(self.reg("EDX") + 8) == 1
        self.picked = self.reg("ECX")
        return int(self.kind[self.picked] != NEUTRAL)

    def clear(self, e):
        """FUN_005dd330(ECX unit, EDX 0): the unit's leader cleared; the run ends here."""
        assert self.reg("EDX") == 0 and self.cleared is None
        self.cleared = self.reg("ECX")
        e.mu.emu_stop()
        return 0

    def run(self, case):
        """FUN_005d8570 on one case: the index of the unit holding the state and of the one whose leader goes, -1 none."""
        e = self.e
        self.case, self.kind, self.paths, self.picked, self.cleared = case, {}, {self.cpath: (case["cx"], case["cy"])}, None, None
        first = 0
        for k, (ux, uy, kind) in enumerate(case["units"]):        # each filed as the room list's new head
            unit, path = self.units[k]
            e.w32(unit, 1)                                        # a monster: a dynamic path
            e.w32(unit + 0x2C, path)
            e.w32(unit + 0xE8, first)
            self.paths[path], self.kind[unit] = (ux, uy), kind
            first = unit
        e.w32(self.room + 0x74, first)
        done = e.call(0x5D8570, SKILL, 1, ecx=self.game, edx=self.caster, limit=200000)
        if self.picked is None:
            assert done == 0 and self.cleared is None, done
            return -1, -1
        assert self.cleared == self.picked, (hex(self.picked), hex(self.cleared))
        index = [unit for unit, _ in self.units].index(self.picked)
        return (index if self.kind[self.picked] != NEUTRAL else -1), index


def parse(line):
    """A case line's fields, or None when malformed."""
    try:
        v = [int(x) for x in line.split()]
    except ValueError:
        return None
    if len(v) < 4 or not 0 <= v[3] <= 8 or len(v) != 4 + 3 * v[3] or not -1 <= v[2] < v[3]:
        return None
    units = [tuple(v[4 + 3 * k:7 + 3 * k]) for k in range(v[3])]
    if any(kind not in (TAKEN, ALLY, CHAMPION, CORPSE, NEUTRAL) for _, _, kind in units):
        return None
    if not all(0 <= c < SPAN for c in (v[0], v[1], *(c for x, y, _ in units for c in (x, y)))):
        return None
    return {"cx": v[0], "cy": v[1], "clicked": v[2], "units": units}


def game():
    """Each case of stdin with game.exe's pick."""
    rig = Rig()
    for line in sys.stdin:
        if not line.strip():
            continue
        case = parse(line)
        if case is None:
            sys.exit(f"bad case: {line.strip()}")
        print(line.strip(), "|", *(k if k >= 0 else "-" for k in rig.run(case)))


def compare(game_path, d2d_path):
    """Line-for-line: `N cases, M differ`; exit 1 on a difference or a bad input."""
    def read(path):
        records = []
        for number, line in enumerate(open(path), 1):
            if not line.strip():
                continue
            case, sep, after = line.strip().partition(" | ")
            parsed = parse(case)
            picks = after.split()
            if not sep or parsed is None or len(picks) != 2 or not all(
                    pick == "-" or pick.isdigit() and int(pick) < len(parsed["units"]) for pick in picks):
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
    elif len(sys.argv) == 4 and sys.argv[1] == "compare":
        compare(sys.argv[2], sys.argv[3])
    else:
        sys.exit(USAGE)
