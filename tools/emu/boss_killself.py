# SPDX-License-Identifier: GPL-3.0-or-later
# gaps-runs: 005a3250 005dfbf0 005dfe00 005dfe20 005dfdb0 005e0020 005e0040 005dfd90
# gaps-runs: 0065a950 0065ac70 0065aa40 0065aa00
"""Whom a boss's death takes with it (MonUMod 22), game.exe's answers for d2d's Fight::quest_death.

    uv run python boss_killself.py                                    # run the cases, compare with the committed file
    uv run python boss_killself.py inc 120 7 > ../../tests/boss_killself_cases.inc
    uv run python boss_killself.py --mutation-check

Real: mod 22's hook LAB_005a3250 and the handler it picks by MonStats class (FUN_005dfe00 Andariel, FUN_005dfe20
Radament, FUN_005dfdb0 Mephisto, FUN_005e0020 Izual, 0x5dfd90 Blood Raven, FUN_005e0040 overseer1), FUN_005dfbf0 and
its unit finder (FUN_0065a950, FUN_0065ac70, FUN_0065aa40, FUN_0065aa00), and the boss's seed. Hooked: the finder's
allocation and free, its room choice (FUN_0065a6b0 0: the boss's own room; FUN_0065a710 keeps it), a unit's room and
town test, spot, alignment (FUN_006259b0) and undead test, event 7 (FUN_005417d0), mod 21 (FUN_005a4850) and the two
missile makers (FUN_0056ede0, FUN_0059fa30: the missile's id is recorded). The room's unit list (room +0x74, next at
+0xe8) is built newest first, as FUN_00619f60 files units.

A case line: `class range seed_low seed_high n` then per unit `class mode alignment killable dx dy`, `|`, each unit's
killself frame (-1 none), `|` the missiles made (ids), `|` the boss's seed after. d2d replays it in
tests/game/test_boss_killself.cpp (Fight::quest_death).
"""
import os
import random
import sys

import emu
from boss_deaths import (ADD_EVENT, ADD_MOD, ALIGNMENT, BOSS_AT, DATA_TABLES, DISPATCH, FRAME, IN_TOWN, MAKE_MISSILE,
                         MISSILE_AT, MISSILE_RANGE, MISSILE_ROW, PATH_X, PATH_Y, RADAMENT_DEATH, ROOM_OF, UNDEAD)

FIND_INIT, FIND_FILL = 0x65A950, 0x65AC70
ALLOC, FREE, OWN_ROOM_ONLY, ROOM_TEST = 0x40B430, 0x40B480, 0x65A6B0, 0x65A710
# Boss MonStats rows: the six mod 22 hands to FUN_005dfbf0 or makes a missile for, then two it does nothing for.
BOSSES = (0x9C, 0xE5, 0x100, 0x10B, 0x1DF, 0xF2, 0x21C, 0xF3)
RADIUS = {0x9C: 35, 0xE5: 35, 0x100: 105, 0x10B: 35, 0x1DF: 35}
RANGE = 375                                                           # radamentdeath's Range in the case files
LIVING, DEAD_KIND, CLONE = 1, 2, 0x14D                                # unit classes: 2 and 0x14d are undead
# Byte patches the cases must notice: FUN_0065aa40's radius test (jg -> jge), FUN_005dfbf0's diabloclone class
# (0x14d -> 0x14e) and its undead-only flag (never asked).
MUTANTS = {"rim_excluded": (0x65AADF, b"\x7d"), "clone_taken": (0x5DFD24, b"\x4e"), "undead_ignored": (0x5DFD12, b"\xeb")}
USAGE = "usage: boss_killself.py [inc N SEED | --mutation-check]"
CASES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "../../tests/boss_killself_cases.inc")


def offsets(rng, radius):
    """A unit's spot off the boss, often just inside or outside the radius."""
    pick = rng.random()
    if pick < 0.35:                                                    # on the rim: dx^2 + dy^2 about radius^2
        x = rng.randint(0, radius)
        y = int((radius * radius - x * x) ** 0.5) + rng.choice((0, 0, 1))
        return rng.choice((-1, 1)) * x, rng.choice((-1, 1)) * y
    reach = radius if pick < 0.85 else radius + 30
    return rng.randint(-reach, reach), rng.randint(-reach, reach)


def gen(count, seed):
    """Deterministic cases: a boss, its seed and the units about it, oldest first."""
    rng = random.Random(seed)
    cases = []
    for index in range(count):
        boss = BOSSES[index % len(BOSSES)]
        units = []
        for _ in range(rng.randint(1, 10)):
            kind = rng.choice((LIVING, LIVING, DEAD_KIND, DEAD_KIND, CLONE))
            mode = rng.choice((1, 1, 1, 1, 0, 12))
            align = rng.choice((0, 0, 0, 0, 1, 2))
            killable = rng.choice((1, 1, 1, 1, 0))
            units.append((kind, mode, align, killable, *offsets(rng, RADIUS.get(boss, 35))))
        cases.append((boss, RANGE, rng.getrandbits(32), rng.getrandbits(32), units))
    return cases


class Rig:
    """One emulator with a boss, a room and its units."""
    def __init__(self, mutant=None):
        """A fresh Emu with the finder's surroundings hooked."""
        e = self.e = emu.Emu()
        if mutant:
            at, patch = MUTANTS[mutant]
            e.mu.mem_write(at, patch)
        self.pos, self.align, self.undead, self.calls, self.missiles = {}, {}, set(), [], []
        self.game = e.alloc(0x2000)
        e.view("game", self.game).frame = FRAME
        tables = e.alloc(0xC00)
        rows = e.alloc(MISSILE_ROW * (RADAMENT_DEATH + 1))
        e.w32(tables + 0xB64, rows)
        e.w32(tables + 0xB6C, RADAMENT_DEATH + 1)
        e.w32(DATA_TABLES, tables)
        self.range_at = rows + RADAMENT_DEATH * MISSILE_ROW + MISSILE_RANGE
        e.hook(PATH_X, lambda e: self.pos[e.arg(0)][0], 1)
        e.hook(PATH_Y, lambda e: self.pos[e.arg(0)][1], 1)
        e.hook(ROOM_OF, lambda e: 1, 1)
        e.hook(IN_TOWN, lambda e: 0, 1)
        e.hook(ALIGNMENT, lambda e: self.align.get(e.arg(0), 2), 1)
        e.hook(UNDEAD, lambda e: int(e.arg(0) in self.undead), 1)
        e.hook(ADD_EVENT, lambda e: self.calls.append((self.reg("EDX"), e.arg(0), e.arg(1))), 4)
        e.hook(ADD_MOD, lambda e: self.calls.append((self.reg("EDX"), "mod", e.arg(0))), 2)
        e.hook(ALLOC, lambda e: e.alloc(0x40), 3)
        e.hook(FREE, lambda e: 0, 3)
        e.hook(OWN_ROOM_ONLY, lambda e: 0, 0)
        e.hook(ROOM_TEST, lambda e: 1, 0)
        e.hook(MISSILE_AT, lambda e: self.missiles.append(e.arg(2)), 5)
        e.hook(MAKE_MISSILE, lambda e: self.missiles.append(e.r32(self.reg("EDX") + 0x10)), 0)
        self.mark = e.brk

    def reg(self, name):
        """The named register's value."""
        return self.e.mu.reg_read(getattr(emu.unicorn.x86_const, "UC_X86_REG_" + name))

    def unit(self, cls, x, y, mode, align, killable, seed=(0, 666)):
        """A monster at a subtile, as FUN_0065aa40 and FUN_005dfbf0 read it."""
        e = self.e
        address, path = e.alloc(0x100), e.alloc(0x40)
        unit = e.view("unit", address)
        unit.type, unit["class"], unit.mode, unit.path = 1, cls, mode, path
        unit.flags = 0x4 | 0x8 if killable else 0x8
        unit.seed_low, unit.seed_high = seed
        self.pos[path] = (x, y)
        self.align[address] = align
        if cls in (DEAD_KIND, CLONE):
            self.undead.add(address)
        return address

    def run(self, case):
        """The case's outcome: (frames per unit, missile ids, the boss's seed after)."""
        boss_class, missile_range, low, high, units = case
        e = self.e
        e.brk = self.mark
        self.pos, self.align, self.undead, self.calls, self.missiles = {}, {}, set(), [], []
        e.mu.mem_write(self.range_at, missile_range.to_bytes(2, "little"))
        boss = self.unit(boss_class, *BOSS_AT, 0, 0, 1, seed=(low, high))
        made = [self.unit(kind, BOSS_AT[0] + dx, BOSS_AT[1] + dy, mode, align, killable)
                for kind, mode, align, killable, dx, dy in units]
        room = e.alloc(0x100)
        e.mu.mem_write(room, bytes(0x100))
        order = made[::-1]
        for unit, following in zip(order, order[1:] + [0]):
            e.w32(unit + 0xE8, following)
        e.w32(room + 0x74, order[0])
        e.hook(ROOM_OF, lambda e: room, 1)
        e.call(DISPATCH, 0, 0, ecx=self.game, edx=boss, limit=2_000_000)
        if self.reg("EIP") != emu.RET_MAGIC:
            raise RuntimeError(f"stopped at {self.reg('EIP'):#x}")
        frames = []
        for unit in made:
            due = [call for call in self.calls if call[0] == unit and call[1] != "mod"]
            mods = [call for call in self.calls if call[0] == unit and call[1] == "mod"]
            if len(due) != len(mods) or len(due) > 1 or (due and (due[0][1] != 7 or mods[0][2] != 21)):
                raise RuntimeError(f"unit got {due} {mods}")
            frames.append(due[0][2] - FRAME if due else -1)
        view = e.view("unit", boss)
        return frames, self.missiles, (view.seed_low, view.seed_high)


def line(case, outcome):
    """The case and game.exe's outcome as a case-file line."""
    boss, missile_range, low, high, units = case
    frames, missiles, seed = outcome
    head = [boss, missile_range, low, high, len(units)] + [value for unit in units for value in unit]
    return (" ".join(map(str, head)) + " | " + " ".join(map(str, frames)) + " | " + " ".join(map(str, missiles))
            + f" | {seed[0]} {seed[1]}")


def parse(text):
    """A case-file line back into its case."""
    head = [int(value) for value in text.split("|")[0].split()]
    units = [tuple(head[5 + 6 * i:11 + 6 * i]) for i in range(head[4])]
    return head[0], head[1], head[2], head[3], units


def committed():
    """The committed case lines."""
    with open(CASES, encoding="utf-8") as cases:
        return [row.strip()[1:-2] for row in cases if row.startswith('"')]


def differences(rows, mutant=None):
    """How many lines game.exe (patched by a mutant) no longer gives."""
    rig = Rig(mutant)
    return sum(line(parse(row), rig.run(parse(row))) != row for row in rows)


def main(args):
    """inc writes the case file; else compare with it, and with --mutation-check the mutants."""
    if args[:1] == ["inc"] and len(args) == 3:
        rig = Rig()
        print("// tools/emu/boss_killself.py inc: game.exe's mod 22 death hook (LAB_005a3250), a case a line.")
        for case in gen(int(args[1]), int(args[2])):
            print(f'"{line(case, rig.run(case))}",')
        return 0
    if args not in ([], ["--mutation-check"]):
        sys.exit(USAGE)
    rows = committed()
    bad = differences(rows)
    if bad or not rows:
        print(f"FAIL: {bad} of {len(rows)} cases differ from game.exe")
        return 1
    print(f"ok: {len(rows)} boss deaths")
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
