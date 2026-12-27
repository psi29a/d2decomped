# SPDX-License-Identifier: GPL-3.0-or-later
"""Inner Sight and Slow Missiles in game.exe 1.14d (SKILLS/SkillAma.cpp): do 6 and its walk's callback.

Run: D2_MPQ_DIR=/path/to/d2 uv run python ama_inner_sight.py [--mutation-check] [--inc > ../../tests/ama_inner_sight_cases.inc]
                                                      [--walk-inc > ../../tests/ama_inner_sight_walk_cases.inc]

# gaps-runs: FUN_005db1c0 FUN_005db150 FUN_0056b7e0 FUN_0056b3e0

FUN_005db1c0 (do 6; ECX game, EDX caster, skill, level) runs for real over a made-up Skills row: its guards
(`auratargetstate` +0x82 in States, `aurastat1` +0x54 in ItemStatCost, both from 0), the calcs in their order
(FUN_00646ca0: auralen +0x60, aurastatcalc1 +0x68, aurarange +0x64) and the walk FUN_0056b7e0 (hooked: its nine
stack words kept). FUN_005db150 then runs for real on a unit with that walk's context, the state put FUN_0056e970
hooked (its descriptor kept). No seed function is called.

Which monsters the walk takes: FUN_0056b7e0 runs for real with its filter FUN_0056b3e0 over one monster per case, with
do 6's stack words (the two rows' masks, the noAura word 1). Hooked: the rooms (FUN_00619790, one holding the unit;
FUN_0056b770 passes), the unit's position (FUN_006488c0 / FUN_00648900), the MonStats tests (FUN_0063e990 undead,
FUN_0063e9f0 boss, FUN_0063edc0 prime evil, FUN_00457490 noAura, FUN_00451f80 the row), FUN_00620bb0 / FUN_0061ab00
(out of town), FUN_00554010 and FUN_00554200 (an enemy unless the monster is on the caster's side).

`--inc` prints rows { auralen, aurarange, the put's length, the walk's radius }; `--walk-inc` rows { aurafilter,
align (0 evil, 1 neutral, 2 the caster's side), boss, noAura, taken }.
"""
import itertools
import sys

import emu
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


class Walk:
    """One monster beside the caster for the real walk (FUN_0056b7e0) and filter (FUN_0056b3e0)."""
    def __init__(self):
        """Lay out the caster, the unit and its room, and hook what the walk and filter ask."""
        self.e = e = emu.Emu()
        self.caster, self.unit, self.game = e.alloc(0x200), e.alloc(0x200), e.alloc(0x200)
        self.room, self.rooms, self.row, path = e.alloc(0x100), e.alloc(8), e.alloc(0x1a8), e.alloc(0x40)
        e.w32(self.unit, 1)
        e.w32(self.unit + 0x10, 1)                     # a living mode
        e.w32(self.unit + 0x2c, path)
        e.w32(self.unit + 0xc4, 0xc)                   # selectable and attackable (flags 0x80, 0x400)
        e.w32(self.room + 0x74, self.unit)
        e.w32(self.rooms, self.room)
        self.kind = {}
        self.taken = 0

        def near(e):
            e.w32(e.arg(1), self.rooms)
            e.w32(e.arg(2), 1)
            return 0

        def take(_):
            self.taken += 1
            return 1

        def answer(name):
            return lambda e: self.kind[name]

        e.hook(0x620bb0, lambda e: self.room, 1)
        e.hook(0x619790, near, 3)
        e.hook(0x56b770, lambda e: 1, 0)
        e.hook(0x45adf0, lambda e: 10, 0)
        e.hook(0x45ae20, lambda e: 20, 0)
        e.hook(0x6488c0, lambda e: 11, 1)
        e.hook(0x648900, lambda e: 20, 1)
        e.hook(0x63e990, lambda e: 0, 1)
        e.hook(0x63e9f0, answer("boss"), 2)
        e.hook(0x63edc0, lambda e: 0, 1)
        e.hook(0x457490, answer("no_aura"), 0)
        e.hook(0x451f80, lambda e: self.row, 0)
        e.hook(0x61ab00, lambda e: 0, 1)
        e.hook(0x554010, lambda e: self.game, 0)
        e.hook(0x554200, lambda e: int(self.kind["align"] != 2), 1)
        self.callback = e.alloc(0x10)
        e.hook(self.callback, take, 0)

    def takes(self, mask, align, boss, no_aura, check_no_aura=1):
        """Whether the walk calls its callback on a unit of this kind."""
        self.kind = {"align": align, "boss": boss, "no_aura": no_aura}
        self.taken = 0
        self.e.call(0x56b7e0, 10, 20, 5, mask, self.callback, 0, check_no_aura, ecx=self.game, edx=self.caster)
        return self.taken


def walk_model(mask, align, boss, no_aura, mutation=None):
    """The walk's reading: enemies only, Slow Missiles no boss, noAura passed by."""
    if align == 2 and mutation != "allies":
        return 0
    if boss and mask & 0x4000:
        return 0
    return int(not no_aura or mutation == "no_aura_kept")


def check_walk(walk, mutation=None):
    """Each monster kind against the reading."""
    cases = 0
    for mask, align, boss, no_aura in itertools.product(FILTERS, (0, 1, 2), (0, 1), (0, 1)):
        got, want = walk.takes(mask, align, boss, no_aura), walk_model(mask, align, boss, no_aura, mutation)
        if got != want:
            return f"mask {mask:#x} align {align} boss {boss} noAura {no_aura}: {got}, want {want}"
        cases += 1
    return cases


def main():
    """Run the checks, print the frozen rows with --inc, or the mutants with --mutation-check."""
    world, walk = World(), Walk()
    if "--walk-inc" in sys.argv:
        print("// Stock game.exe 1.14d, FUN_0056b7e0 with FUN_0056b3e0 on do 6's masks; generated by tools/emu/ama_inner_sight.py --walk-inc.")
        print("// { aurafilter, align (0 evil, 1 neutral, 2 the caster's side), boss, noAura, taken }")
        for mask, align, boss, no_aura in itertools.product(FILTERS, (0, 1, 2), (0, 1), (0, 1)):
            print(f"{{ {mask:#x}, {align}, {boss}, {no_aura}, {walk.takes(mask, align, boss, no_aura)} }},")
        return
    if "--inc" in sys.argv:
        print("// Stock game.exe 1.14d, FUN_005db1c0 -> FUN_005db150; generated by tools/emu/ama_inner_sight.py --inc.")
        print("// { auralen, aurarange, the put's length, the walk's radius }")
        for length, radius in ((200, 20), (2100, 20), (3100, 20), (300, 13), (4650, 33)):
            world.cast(FILTERS[0], length, radius, -40, 1)
            walk_radius, context = world.walk[4], world.walk[8]
            print(f"{{ {length}, {radius}, {context[2]}, {walk_radius} }},")
        return
    counts = (check_guards(world), check_do(world), check_walk(walk))
    for count in counts:
        skill_rig.check(isinstance(count, int), count)
    print("ok: {} guard, {} do and callback, {} walk cases".format(*counts))
    if "--mutation-check" in sys.argv:
        for mutation in ("radius_first", "no_filter", "divided"):
            caught = check_do(world, mutation)
            skill_rig.check(isinstance(caught, str), f"mutation {mutation} not caught")
            print(f"caught {mutation}: {caught[:140]}")
        for mutation in ("allies", "no_aura_kept"):
            caught = check_walk(walk, mutation)
            skill_rig.check(isinstance(caught, str), f"mutation {mutation} not caught")
            print(f"caught {mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()
