# SPDX-License-Identifier: GPL-3.0-or-later
"""Inner Sight and Slow Missiles in game.exe 1.14d (SKILLS/SkillAma.cpp): do 6 and its walk's callback.

Run: D2_MPQ_DIR=/path/to/d2 uv run python ama_inner_sight.py [--mutation-check] [--inc > ../../tests/ama_inner_sight_cases.inc]

# gaps-runs: FUN_005db1c0 FUN_005db150

FUN_005db1c0 (do 6; ECX game, EDX caster, skill, level) runs for real over a made-up Skills row: its guards
(`auratargetstate` +0x82 in States, `aurastat1` +0x54 in ItemStatCost, both from 0), the calcs in their order
(FUN_00646ca0: auralen +0x60, aurastatcalc1 +0x68, aurarange +0x64) and the walk FUN_0056b7e0 (hooked: its nine
stack words kept). FUN_005db150 then runs for real on a unit with that walk's context, the state put FUN_0056e970
hooked (its descriptor kept). The walk itself, its filter and its noAura skip are area_walk.py's and aura_filter.py's.
No seed function is called.

`--inc` prints rows { auralen, aurarange, the put's length, the walk's radius }.
"""
import itertools
import sys

import skill_rig

DO, CALLBACK = 0x5db1c0, 0x5db150
CALC, WALK, PUT = 0x646ca0, 0x56b7e0, 0x56e970
SKILL, STATE, STAT = 8, 0x3b, 31
LENGTH_CALC, RANGE_CALC, VALUE_CALC = 0x1001, 0x1002, 0x1003
FILTERS = (0x8583, 0xc583)              # Inner Sight's and Slow Missiles' aurafilter


class World:
    """The made-up caster, row and units, with the function's callees hooked."""
    def __init__(self):
        """Lay out the units and tables and set the hooks."""
        self.rig = rig = skill_rig.Rig({CALC: ("", 4), WALK: ("cd", 9), PUT: ("c", 0)})
        e = rig.e
        self.row = rig.skill_tables(SKILL)
        rig.half(self.row + 0x82, STATE)
        rig.half(self.row + 0x54, STAT)
        for offset, calc in ((0x60, LENGTH_CALC), (0x64, RANGE_CALC), (0x68, VALUE_CALC)):
            e.w32(self.row + offset, calc)
        self.game, self.caster, self.unit = e.alloc(0x200), e.alloc(0x200), e.alloc(0x200)
        self.walk = self.put = None
        rig.answers.update({WALK: self.keep_walk, PUT: self.keep_put})

    def keep_walk(self, entry):
        """Read the walk's context while its pointer is live."""
        _, game, caster, x, y, radius, mask, callback, context, count, _file, _line = entry
        self.walk = (game, caster, x, y, radius, mask, callback, count, self.rig.words(context, 6))
        return 1

    def keep_put(self, entry):
        """Read what the state call was given while its pointer is live."""
        self.put = self.rig.words(entry[1], 9)
        return 1

    def cast(self, filter_mask, length, radius, value, level, skill=SKILL):
        """Run the do once with the calcs' answers given."""
        rig = self.rig
        rig.e.w32(self.row + 0x50, filter_mask)
        rig.answers[CALC] = lambda c: {LENGTH_CALC: length, RANGE_CALC: radius, VALUE_CALC: value}[c[2]]
        self.walk = self.put = None
        return rig.run(DO, skill, level, ecx=self.game, edx=self.caster)


def check_guards(world):
    """Cases the do refuses, with nothing done after."""
    rig, cases = world.rig, 0
    for what, offset, bad, good in (("state -1", 0x82, -1, STATE), ("state past States", 0x82, 0x100, STATE),
                                    ("aurastat1 -1", 0x54, -1, STAT), ("aurastat1 past ItemStatCost", 0x54, 0x200, STAT)):
        rig.half(world.row + offset, bad)
        skill_rig.check(world.cast(FILTERS[0], 200, 20, -40, 1) == 0 and rig.log == [], f"{what}: {rig.log}")
        rig.half(world.row + offset, good)
        cases += 1
    for skill in (-1, skill_rig.SKILLS):
        got = world.cast(FILTERS[0], 200, 20, -40, 1, skill=skill & 0xffffffff)
        skill_rig.check(got == 0 and rig.log == [], f"skill {skill}: {rig.log}")
        cases += 1
    return cases


def check_do(world, mutation=None):
    """The do's walk context and state call against the reading."""
    cases = 0
    for filter_mask, (level, length), radius, value in itertools.product(
            FILTERS, ((1, 200), (20, 2100), (30, 3100)), (0, 20, 26), (-40, -500)):
        got = world.cast(filter_mask, length, radius, value, level)
        calls = [entry for entry in world.rig.log if entry[0] == CALC]
        want_calls = [(CALC, world.caster, calc, SKILL, level) for calc in (LENGTH_CALC, VALUE_CALC, RANGE_CALC)]
        if mutation == "radius_first":
            want_calls.reverse()
        skill_rig.check(got == 1, f"do returned {got}")
        if calls != want_calls:
            return f"calcs {calls}"
        game, caster, x, y, got_radius, mask, callback, count, context = world.walk
        want_mask = 0 if mutation == "no_filter" else filter_mask
        need = (world.game, world.caster, 0, 0, radius, want_mask, CALLBACK, 1)
        if (game, caster, x, y, got_radius, mask, callback, count) != need:
            return f"walk {world.walk[:8]}, want {need}"
        skill_rig.check(context == [SKILL, level, length & 0xffffffff, STATE, STAT, value & 0xffffffff], f"context {context}")
        # the walk's context: the game, the caster, 0, and the do's six words
        data = world.rig.e.put(b"".join(word.to_bytes(4, "little") for word in context))
        walk_context = world.rig.e.put(b"".join(word.to_bytes(4, "little") for word in (world.game, world.caster, 0, data)))
        world.rig.run(CALLBACK, ecx=walk_context, edx=world.unit)
        put = world.put
        need = [world.caster, world.unit, SKILL, level, length & 0xffffffff, STAT, value & 0xffffffff, STATE, 0]
        if mutation == "divided":
            need[4] = length // 4
        if put != need:
            return f"put {put}, want {need}"
        cases += 1
    return cases


def main():
    """Run the checks, print the frozen rows with --inc, or the mutants with --mutation-check."""
    world = World()
    if "--inc" in sys.argv:
        print("// Stock game.exe 1.14d, FUN_005db1c0 -> FUN_005db150; generated by tools/emu/ama_inner_sight.py --inc.")
        print("// { auralen, aurarange, the put's length, the walk's radius }")
        for length, radius in ((200, 20), (2100, 20), (3100, 20), (300, 13), (4650, 33)):
            world.cast(FILTERS[0], length, radius, -40, 1)
            walk_radius, context = world.walk[4], world.walk[8]
            print(f"{{ {length}, {radius}, {context[2]}, {walk_radius} }},")
        return
    counts = (check_guards(world), check_do(world))
    for count in counts:
        skill_rig.check(isinstance(count, int), count)
    print("ok: {} guard, {} do and callback cases".format(*counts))
    if "--mutation-check" in sys.argv:
        for mutation in ("radius_first", "no_filter", "divided"):
            caught = check_do(world, mutation)
            skill_rig.check(isinstance(caught, str), f"mutation {mutation} not caught")
            print(f"caught {mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()
