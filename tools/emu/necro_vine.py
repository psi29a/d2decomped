# SPDX-License-Identifier: GPL-3.0-or-later
"""The vines' do in game.exe 1.14d (SKILLS/SkillNec.cpp, FUN_005c6a80: Plague Poppy, Cycle of Life, Vines).

Run: D2_MPQ_DIR=/path/to/d2 uv run python necro_vine.py [--mutation-check] [--inc > ../../tests/necro_vine_cases.inc]

# gaps-runs: FUN_005c6a80

FUN_005c6a80 (do 115; ECX game, EDX caster, skill, level) runs for real over a made-up Skills row: its guards (the
skill, a summon class from FUN_0056e620, pettype +0xbe in PetType), the caster's +0xc4 |= 0x40, petmax +0xc0, the
spawn request to FUN_0056d940 (mode 8), then on the pet made FUN_005b1900, state 150 (FUN_00639db0, vine_beast),
stat 12 (level) set to calc2 (+0x13c) and no lower than 1 (FUN_00627260), and FUN_005c4470 with the skill and level.
All of those are hooked. No seed function is called, and no other stat of the pet is touched here.

`--inc` prints rows { calc2, the level set }.
"""
import itertools
import sys

import skill_rig

DO = 0x5c6a80
CLASS, CALC, SPAWN, THINK, STATE, SET, PASSIVES = 0x56e620, 0x646ca0, 0x56d940, 0x5b1900, 0x639db0, 0x627260, 0x5c4470
SKILL, PETMAX_CALC, LEVEL_CALC, PET_TYPES = 241, 0x1001, 0x1002, 20


class World:
    """The made-up caster, row and units, with the function's callees hooked."""
    def __init__(self):
        """Lay out the units and tables and set the hooks."""
        self.rig = rig = skill_rig.Rig({CLASS: ("cd", 5), CALC: ("", 4), SPAWN: ("cd", 0), THINK: ("cd", 2),
                                        STATE: ("", 3), SET: ("", 4), PASSIVES: ("cd", 4)})
        e = rig.e
        self.row = rig.skill_tables(SKILL)
        e.w32(rig.tables + 0xbf0, PET_TYPES)
        e.w32(self.row + 0xc0, PETMAX_CALC)
        e.w32(self.row + 0x13c, LEVEL_CALC)
        self.game, self.caster, self.pet = e.alloc(0x200), e.alloc(0x200), e.alloc(0x200)
        e.w32(self.caster + 0xd0, 0x1234)
        self.request = None
        rig.answers[SPAWN] = self.keep

    def keep(self, entry):
        """Read the spawn request while its pointer is live; answer with the pet or none."""
        self.request = self.rig.words(entry[2], 9)
        return self.pet if self.made else 0

    def run(self, summoned, pettype, petmax, level, made, skill=SKILL):
        """Call the game.exe function on one case and read back what it did."""
        rig = self.rig
        rig.e.mu.mem_write(self.row + 0xbe, bytes([pettype & 0xff]))
        rig.e.w32(self.caster + 0xc4, 0)
        rig.answers.update({CLASS: summoned, CALC: lambda c: {PETMAX_CALC: petmax, LEVEL_CALC: level}[c[2]]})
        self.made, self.request = made, None
        return rig.run(DO, skill, 9, ecx=self.game, edx=self.caster)


def sweep(world, mutation=None):
    """Run every case against the reading; return the count, or the first difference as text."""
    rig, count = world.rig, 0
    for summoned, pettype, petmax, level, made in itertools.product(
            (-1, 0, 425), (-128, -1, 0, 3, PET_TYPES - 1, PET_TYPES, 127), (1, 3), (-5, 0, 1, 2, 80), (0, 1)):
        got = world.run(summoned, pettype, petmax, level, made)
        valid = summoned >= 0 and 0 <= pettype < PET_TYPES
        want = int(bool(valid and made))
        floor = 0 if mutation == "no_floor" else 1
        sets = [entry for entry in rig.log if entry[0] == SET]
        if got != want:
            return f"class {summoned} pettype {pettype} level {level} made {made}: {got}, want {want}"
        if not valid:
            skill_rig.check(rig.called() == [CLASS] and world.request is None, f"refused: {rig.log}")
        else:
            need = [0, world.caster, summoned, 0, 8, 0, 0, pettype, petmax]
            if mutation == "petmax_as_level":
                need[8] = level & 0xffffffff
            if world.request != need:
                return f"request {world.request}, want {need}"
            skill_rig.check(rig.e.r32(world.caster + 0xc4) == 0x40, "the caster's flag")
        if want:
            order = [CLASS, CALC, SPAWN, THINK, STATE, CALC, SET, PASSIVES]
            skill_rig.check(rig.called() == order, f"order {rig.log}")
            skill_rig.check(rig.log[3] == (THINK, world.game, world.pet, 0, 0x1234), f"filed {rig.log[3]}")
            skill_rig.check(rig.log[4] == (STATE, world.pet, 150, 1), f"state {rig.log[4]}")
            skill_rig.check(rig.log[7] == (PASSIVES, world.game, world.caster, world.pet, SKILL, 9, 0), f"passives {rig.log[7]}")
            if sets != [(SET, world.pet, 12, max(level, floor) & 0xffffffff, 0)]:
                return f"level {level}: set {sets}"
        count += 1
    for skill in (0xffffffff, skill_rig.SKILLS):
        got = world.run(425, 3, 1, 5, 1, skill=skill)
        if got != 0 or rig.log != []:
            return f"skill {skill}: {got} {rig.log}"
        count += 1
    return count


def main():
    """Run the checks, print the frozen rows with --inc, or the mutants with --mutation-check."""
    skill_rig.usage("--mutation-check", "--inc")
    world = World()
    if "--inc" in sys.argv:
        print("// Stock game.exe 1.14d, FUN_005c6a80; generated by tools/emu/necro_vine.py --inc.")
        print("// { calc2, the level set on the vine }")
        for level in (-5, 0, 1, 2, 16, 45, 99, 130):
            world.run(425, 3, 1, level, 1)
            (entry,) = [entry for entry in world.rig.log if entry[0] == SET]
            print(f"{{ {level}, {entry[3]} }},")
        return
    count = sweep(world)
    skill_rig.check(isinstance(count, int), count)
    print(f"ok: {count} FUN_005c6a80 vine cases")
    if "--mutation-check" in sys.argv:
        for mutation in ("no_floor", "petmax_as_level"):
            caught = sweep(world, mutation)
            skill_rig.check(isinstance(caught, str), f"mutation {mutation} not caught")
            print(f"caught {mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()
