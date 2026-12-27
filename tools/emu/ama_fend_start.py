# SPDX-License-Identifier: GPL-3.0-or-later
"""Fend's start in game.exe 1.14d (SKILLS/SkillAma.cpp, FUN_005dae30): how many hits, and at whom first.

Run: D2_MPQ_DIR=/path/to/d2 uv run python ama_fend_start.py [--mutation-check] [--inc > ../../tests/ama_fend_start_cases.inc]
                                                     [--walk-inc > ../../tests/ama_fend_start_walk_cases.inc]

# gaps-runs: FUN_005dae30 FUN_0056bc80 FUN_0056b7e0 FUN_0056b3e0

FUN_005dae30 (start 9; ECX game, EDX caster, skill, level) runs for real over a made-up Skills row, FUN_0056e510
(the reach: FUN_00622870's weapon range + 4) with it. Hooked: the caster's skill-in-use FUN_00620250, the weapon
range FUN_00622870, the unit cast at FUN_00553540, the ring pick FUN_0056bd10 (no target), the count FUN_0056bc80
(a target), the calc FUN_00646ca0 (calc1, +0x138) and the three setters on the skill in use (FUN_00644560 the count,
FUN_006445a0 / FUN_006445e0 the target's type and id). Both walks take filter 0x20003 (0x2a783 with
FUN_0056bc80's own bits). No seed function is called.

Whom the count takes: FUN_0056bc80 runs for real with its walk FUN_0056b7e0 and filter FUN_0056b3e0 over one unit
(skill_rig.Walk), a player or a monster, with FUN_005dae30's 0x20003 (0x2a783 in all).

`--inc` prints rows { enemies in reach, calc1, a target clicked, the count set }; `--walk-inc` rows { a player, an
enemy, dead, in melee, a clear line, counted }.
"""
import itertools
import sys

import skill_rig

START = 0x5dae30
USED, WEAPON_RANGE, CAST_AT, PICK, COUNT = 0x620250, 0x622870, 0x553540, 0x56bd10, 0x56bc80
CALC, SET_COUNT, SET_TYPE, SET_ID = 0x646ca0, 0x644560, 0x6445a0, 0x6445e0
SKILL, CALC1 = 30, 0x1001


class World:
    """The made-up caster, row and units, with the function's callees hooked."""
    def __init__(self):
        """Lay out the units and tables and set the hooks."""
        self.rig = rig = skill_rig.Rig({USED: ("", 1), WEAPON_RANGE: ("", 1), CAST_AT: ("", 2), PICK: ("cd", 6),
                                        COUNT: ("cd", 4), CALC: ("", 4), SET_COUNT: ("", 2), SET_TYPE: ("", 2),
                                        SET_ID: ("", 2)})
        e = rig.e
        self.row = rig.skill_tables(SKILL)
        e.w32(self.row + 0x138, CALC1)
        self.game, self.caster, self.used, self.target = (e.alloc(0x200) for _ in range(4))
        e.w32(self.target, 1)
        e.w32(self.target + 0xc, 0x42)

    def run(self, found, calc1, clicked, weapon_range=2, has_skill=True, skill=SKILL):
        """Call the game.exe function on one case and read back what it did."""
        def pick(entry):
            """Answer the ring pick and write the count it hands back."""
            self.rig.e.w32(entry[-1], found)
            return self.target if found else 0
        self.rig.answers = {USED: self.used if has_skill else 0, WEAPON_RANGE: weapon_range,
                            CAST_AT: self.target if clicked else 0, PICK: pick, COUNT: found, CALC: calc1}
        return self.rig.run(START, skill, 7, ecx=self.game, edx=self.caster)


def expected(world, found, calc1, clicked, weapon_range, mutation=None):
    """The hooked calls and count the reading expects for one case."""
    log = [(USED, world.caster), (WEAPON_RANGE, world.caster), (CAST_AT, world.game, world.caster)]
    radius = weapon_range + (0 if mutation == "no_extra_reach" else 4)
    if clicked:
        log.append((COUNT, world.game, world.caster, 0, 0, radius, 0x20003))
    else:
        log.append((PICK, world.game, world.caster, 0, 0, radius, 0x20003, 0xffffffff, None))
        if not found and mutation != "set_target_when_none":
            log.append((SET_COUNT, world.used, 0))
            return log, 0
    count = found if mutation == "uncapped" else min(found, calc1)
    log += [(CALC, world.caster, CALC1, SKILL, 7), (SET_COUNT, world.used, count), (SET_TYPE, world.used, 1),
            (SET_ID, world.used, 0x42)]
    return log, count


def sweep(world, mutation=None):
    """Run every case against the reading; return the count, or the first difference as text."""
    count = 0
    for found, calc1, clicked, weapon_range in itertools.product((0, 1, 3, 11, 12, 13, 40), (1, 2, 12), (0, 1), (1, 2, 5)):
        got = world.run(found, calc1, clicked, weapon_range)
        want, hits = expected(world, found, calc1, clicked, weapon_range, mutation)
        log = [(*entry[:-1], None) if entry[0] == PICK else entry for entry in world.rig.log]
        if got != 1 or log != want:
            return f"found {found} calc1 {calc1} clicked {clicked} range {weapon_range}: {got} {log}, want {want}"
        count += 1
    for what, got in (("no skill in use", world.run(3, 12, 1, has_skill=False)),
                      ("skill -1", world.run(3, 12, 1, skill=0xffffffff)),
                      ("skill past Skills", world.run(3, 12, 1, skill=skill_rig.SKILLS))):
        skill_rig.check(got == 0 and CALC not in world.rig.called(), f"{what}: {world.rig.log}")
        count += 1
    return count


def counted(walk, player, enemy, dead, melee, clear):
    """FUN_0056bc80's count of one unit of this kind at reach 4."""
    walk.e.w32(walk.unit, 0 if player else 1)
    walk.e.w32(walk.unit + 0x10, (0x11 if player else 0xc) if dead else 1)
    walk.kind = {"enemy": enemy, "melee": melee, "blocked": 1 - clear}
    return skill_rig.call(walk.e, COUNT, 0, 0, 4, 0x20003, ecx=walk.game, edx=walk.caster)


def check_walk(walk, mutation=None):
    """Players and monsters counted: enemies, living, in melee, over a clear line."""
    cases = 0
    for player, enemy, dead, melee, clear in itertools.product((0, 1), (0, 1), (0, 1), (0, 1), (0, 1)):
        got = counted(walk, player, enemy, dead, melee, clear)
        want = int(bool(enemy and not dead and melee and (clear or mutation == "any_line")))
        if mutation == "monsters_only" and player:
            want = 0
        if got != want:
            return f"player {player} enemy {enemy} dead {dead} melee {melee} clear {clear}: {got}, want {want}"
        cases += 1
    return cases


def main():
    """Run the checks, print the frozen rows with --inc, or the mutants with --mutation-check."""
    skill_rig.usage("--mutation-check", "--inc", "--walk-inc")
    world, walk = World(), skill_rig.Walk()
    if "--walk-inc" in sys.argv:
        print("// Stock game.exe 1.14d, FUN_0056bc80 -> FUN_0056b7e0 -> FUN_0056b3e0; generated by tools/emu/ama_fend_start.py --walk-inc.")
        print("// { a player, an enemy, dead, in melee, a clear line, counted }")
        for kind in itertools.product((0, 1), (0, 1), (0, 1), (0, 1), (0, 1)):
            print("{{ {}, {}, {}, {}, {}, {} }},".format(*kind, counted(walk, *kind)))
        return
    if "--inc" in sys.argv:
        print("// Stock game.exe 1.14d, FUN_005dae30; generated by tools/emu/ama_fend_start.py --inc.")
        print("// { enemies in reach, calc1, a target clicked, the count set }")
        for found, calc1, clicked in itertools.product((0, 1, 2, 4, 6), (1, 3, 12), (0, 1)):
            world.run(found, calc1, clicked)
            hits = [entry[2] for entry in world.rig.log if entry[0] == SET_COUNT]
            print(f"{{ {found}, {calc1}, {clicked}, {hits[0]} }},")
        return
    count = sweep(world)
    skill_rig.check(isinstance(count, int), count)
    walked = check_walk(walk)
    skill_rig.check(isinstance(walked, int), walked)
    print(f"ok: {count} FUN_005dae30 start cases, {walked} walk cases")
    if "--mutation-check" in sys.argv:
        for mutation in ("no_extra_reach", "uncapped", "set_target_when_none"):
            caught = sweep(world, mutation)
            skill_rig.check(isinstance(caught, str), f"mutation {mutation} not caught")
            print(f"caught {mutation}: {caught[:140]}")
        for mutation in ("monsters_only", "any_line"):
            caught = check_walk(walk, mutation)
            skill_rig.check(isinstance(caught, str), f"mutation {mutation} not caught")
            print(f"caught {mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()
