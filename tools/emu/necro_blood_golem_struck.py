# SPDX-License-Identifier: GPL-3.0-or-later
"""A Blood Golem struck, in game.exe 1.14d: aura event function 26, FUN_005c6690 (SKILLS/SkillNec.cpp).

Run: D2_MPQ_DIR=/path/to/d2 uv run python necro_blood_golem_struck.py [--mutation-check]

# gaps-runs: FUN_005c6690

FUN_005c6690 (ECX game, EDX event, the golem, the striker, the hit record, two more words) runs for real with the
Param5 getter FUN_004e6c70 (skill record +0x158) and MulDiv FUN_00483360. Hooked: the golem's owner FUN_0058f0d0,
the dead test FUN_005541b0, the stat getter and setter FUN_00625480 / FUN_00627260 (6: life) and the MonStats row
FUN_00451f80 (its +0x170 skill). No seed function is called.
"""
import itertools
import sys

import skill_rig

HANDLER = 0x5c6690
OWNER, DEAD, GET, SET, MONSTATS = 0x58f0d0, 0x5541b0, 0x625480, 0x627260, 0x451f80
SKILL = 85


class World:
    """The made-up caster, row and units, with the function's callees hooked."""
    def __init__(self):
        """Lay out the units and tables and set the hooks."""
        self.rig = rig = skill_rig.Rig({OWNER: ("c", 0), DEAD: ("c", 0), GET: ("", 3), SET: ("", 4), MONSTATS: ("c", 0)})
        e = rig.e
        self.row = rig.skill_tables(SKILL)
        self.golem, self.owner, self.record, self.monstats = (e.alloc(0x200) for _ in range(4))
        e.w32(self.golem, 1)
        e.w32(self.golem + 4, 290)

    def run(self, percent, life, total, owner=True, dead=False, skill=SKILL, kind=1, golem=True, record=True):
        """Call the game.exe function on one case and read back what it did."""
        rig, e = self.rig, self.rig.e
        e.w32(self.row + 0x158, percent)
        e.w32(self.golem, kind)
        e.w32(self.record + 0x4c, total)
        rig.half(self.monstats + 0x170, skill)
        rig.answers = {OWNER: self.owner if owner else 0, DEAD: int(dead), GET: life, MONSTATS: self.monstats}
        result = rig.run(HANDLER, self.golem if golem else 0, 0, self.record if record else 0, 0, 0)
        left = e.s32(self.record + 0x4c)
        sets = [entry for entry in rig.log if entry[0] == SET]
        return result, sets, left


def model(world, percent, life, total, owner, dead, skill, kind, golem, record, mutation=None):
    """The reading of the function: what it should return and write for one case."""
    if not golem or not record or kind != 1 or total <= 0 or not owner or dead or (life < 0x100 and mutation != "no_floor_gate"):
        return 0, [], total
    if skill < 0:
        return 0, [], total
    share = int(total * percent / 100)
    if mutation == "no_clamp":
        after = life - share
    else:
        after = max(life - share, 0x100)
    left = total - share
    if left < 1 and mutation != "negative_total":
        left = 0
    return 1, [(SET, world.owner, 6, after & 0xffffffff, 0)], left


def sweep(world, mutation=None):
    """Run every case against the reading; return the count, or the first difference as text."""
    count = 0
    for percent, life, total, owner, dead, skill, kind, golem, record in itertools.product(
            (0, 30, 100, 150), (0, 0xff, 0x100, 0x2000), (0, 1, 0x1000, 0x10000), (True, False), (False, True),
            (-1, SKILL), (0, 1), (True, False), (True, False)):
        args = (percent, life, total, owner, dead, skill, kind, golem, record)
        got = world.run(percent, life, total, owner, dead, skill, kind, golem, record)
        want = model(world, *args, mutation=mutation)
        if got != want:
            return f"{args}: game {got}, model {want}"
        count += 1
    return count


def main():
    """Run the checks, print the frozen rows with --inc, or the mutants with --mutation-check."""
    skill_rig.usage("--mutation-check")
    world = World()
    count = sweep(world)
    skill_rig.check(isinstance(count, int), count)
    print(f"ok: {count} FUN_005c6690 cases")
    if "--mutation-check" in sys.argv:
        for mutation in ("no_floor_gate", "no_clamp", "negative_total"):
            caught = sweep(world, mutation)
            skill_rig.check(isinstance(caught, str), f"mutation {mutation} not caught")
            print(f"caught {mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()
