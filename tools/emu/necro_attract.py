# SPDX-License-Identifier: GPL-3.0-or-later
"""Attract in game.exe 1.14d (SKILLS/SkillNec.cpp): its do, the walk's callback and the state's end.

Run: D2_MPQ_DIR=/path/to/d2 uv run python necro_attract.py [--mutation-check] [--inc > ../../tests/necro_attract_cases.inc]

# gaps-runs: FUN_005c3b90 FUN_005c3bcc FUN_005c3b30 FUN_005c3b00 FUN_005c31f0 FUN_005c37a0

FUN_005c3b90 (do 59; ECX game, EDX caster, skill, level; 0x5c3bcc is the rest of it) runs for real over a made-up
Skills row: the unit cast at (FUN_00553540), its gate FUN_005c31f0 (real), the guards, the caster's flag, the lure's
alignment 1, unit list 9 and party leave, the calcs, the divisor (FUN_005c37a0, real), the walk FUN_0056e780 round
the caster's target (hooked: arguments and descriptor kept) and the lure's state. FUN_005c3b30, the walk's callback,
then runs for real on each unit with that descriptor, and FUN_005c3b00, the state's end callback. Hooked: the gate's
tests (FUN_006259b0, FUN_0056e2f0, FUN_005541b0, FUN_00620bb0, FUN_0061ab00, FUN_00554200), FUN_005543b0,
FUN_005b1990, FUN_0056e580, the calcs FUN_00646ca0, FUN_00611d30, FUN_0056e970, FUN_00573090, FUN_005417d0, and for
the end callback FUN_00639db0, FUN_00554010, FUN_005b1a90. No seed function is called.

`--inc` prints the gate's rows { align, dead, swappable, in town, taken } (the lure's and each walked unit's).
"""
import itertools
import struct
import sys

import skill_rig

ATTRACT, CALLBACK, REMOVE = 0x5c3b90, 0x5c3b30, 0x5c3b00
CAST_AT, ALIGNMENT, SWAPS, DEAD, ROOM, TOWN, HOSTILE = 0x553540, 0x6259b0, 0x56e2f0, 0x5541b0, 0x620bb0, 0x61ab00, 0x554200
ALIGN, LIST, PARTY, CALC, ROW, WALK, PUT = 0x5543b0, 0x5b1990, 0x56e580, 0x646ca0, 0x611d30, 0x56e780, 0x56e970
COMMAND, EVENT, STATE_OFF, OWNER, UNLIST = 0x573090, 0x5417d0, 0x639db0, 0x554010, 0x5b1a90
SKILL, STATE = 86, 0x39
RANGE_CALC, LENGTH_CALC = 0x1001, 0x1002
FRAME, ROOM_PTR = 5000, 0x33330000

HOOKS = {CAST_AT: ("", 2), ALIGNMENT: ("", 1), SWAPS: ("cd", 0), DEAD: ("c", 0), ROOM: ("", 1), TOWN: ("", 1),
         HOSTILE: ("cd", 1), ALIGN: ("cd", 1), LIST: ("cd", 2), PARTY: ("c", 0), CALC: ("", 4), ROW: ("", 1),
         WALK: ("cd", 4), PUT: ("c", 0), COMMAND: ("cd", 1), EVENT: ("cd", 4), STATE_OFF: ("", 3), OWNER: ("c", 0),
         UNLIST: ("cd", 0)}


class World:
    """The made-up caster, row and units, with the function's callees hooked."""
    def __init__(self):
        """Lay out the units and tables and set the hooks."""
        self.rig = rig = skill_rig.Rig(HOOKS)
        e = rig.e
        self.row = rig.skill_tables(SKILL)
        rig.half(self.row + 0x54, -1)
        e.w32(self.row + 0x50, 2)
        rig.half(self.row + 0x82, STATE)
        e.w32(self.row + 0x60, LENGTH_CALC)
        e.w32(self.row + 0x64, RANGE_CALC)
        self.game, self.caster, self.lure, self.unit = (e.alloc(n) for n in (0x2000, 0x200, 0x200, 0x200))
        e.w32(self.game + 0xa8, FRAME)
        e.w32(self.lure, 1)
        e.w32(self.lure + 0xc, 0x777)
        e.w32(self.unit, 1)
        self.record = e.alloc(0x100)
        self.walk = self.put = None
        rig.answers.update({WALK: self.keep_walk, PUT: self.keep_put, ROOM: ROOM_PTR, CAST_AT: self.lure})

    def keep_walk(self, entry):
        """Read the walk's context while its pointer is live."""
        _, game, mask, caster, radius, callback, context = entry
        self.walk = (game, mask, caster, radius, callback, self.rig.e.read(context, 0x1c))
        return 1

    def keep_put(self, entry):
        """Read what the state call was given while its pointer is live."""
        self.put = self.rig.words(entry[1], 9)
        return 1

    def gate(self, align, dead, swaps, town, hostile):
        """Answer the walk's per-unit tests for one case."""
        self.rig.answers.update({ALIGNMENT: align, DEAD: dead, SWAPS: swaps, TOWN: town, HOSTILE: hostile})

    def cast(self, difficulty, divisor, length, radius, level=20, skill=SKILL, lure=(0, 0, 1, 0, 1), lure_type=1):
        """Run the do once with the calcs' answers given."""
        rig, e = self.rig, self.rig.e
        e.w32(self.record + 0x1c, divisor)
        e.mu.mem_write(self.game + 0x6d, bytes([difficulty]))
        e.w32(self.caster + 0xc4, 0)
        e.w32(self.lure, lure_type)
        e.w32(self.lure + 0xc4, 0)
        rig.answers.update({CALC: lambda c: {RANGE_CALC: radius, LENGTH_CALC: length}[c[2]], ROW: self.record})
        self.gate(*lure)
        self.walk = self.put = None
        return rig.run(ATTRACT, skill, level, ecx=self.game, edx=self.caster)

    def on_unit(self, align, dead, swaps, town, hostile):
        """Run the walk's callback on one unit."""
        self.gate(align, dead, swaps, town, hostile)
        context = self.rig.e.put(self.walk[5])
        return self.rig.run(CALLBACK, ecx=self.unit, edx=context)

    def gate_log(self, unit, align, dead, swaps, town, hostile, mutation=None):
        """FUN_005c31f0's calls on `unit` and whether it takes it."""
        log = [(ALIGNMENT, unit)]
        if align == 0 or mutation == "allow_any_alignment":
            log.append((SWAPS, unit, 0x13))
            if swaps or mutation == "ignore_swappable":
                log.append((DEAD, unit))
                if not dead or mutation == "allow_dead":
                    log += [(ROOM, unit), (TOWN, ROOM_PTR)]
                    if not town or mutation == "ignore_town":
                        log.append((HOSTILE, self.game, self.caster, unit))
                        return log, int(bool(hostile))
        return log, 0


def check_guards(world):
    """Cases the do refuses, with nothing done after."""
    rig, e, cases = world.rig, world.rig.e, 0
    for what, offset, value in (("state -1", 0x82, -1), ("state past States", 0x82, 0x100), ("aurastat1 -2", 0x54, -2),
                                ("aurastat1 past ItemStatCost", 0x54, 0x200)):
        good = struct.unpack("<h", e.read(world.row + offset, 2))[0]
        rig.half(world.row + offset, value)
        skill_rig.check(world.cast(0, 1, 300, 9) == 0 and ALIGN not in rig.called() and e.r32(world.caster + 0xc4) == 0,
                        f"{what}: {rig.log}")
        rig.half(world.row + offset, good)
        cases += 1
    for skill in (-1, skill_rig.SKILLS):
        skill_rig.check(world.cast(0, 1, 300, 9, skill=skill & 0xffffffff) == 0 and rig.log == [], f"skill {skill}")
        cases += 1
    return cases


def check_do(world, mutation=None):
    """The do's walk context and state call against the reading."""
    cases = 0
    for (difficulty, divisor), (level, radius, length), lure_type in itertools.product(
            ((0, 1), (1, 2), (2, 4)), ((1, 9, 300), (20, 9, 2010), (30, 9, 2910)), (1, 0)):
        got = world.cast(difficulty, divisor, length, radius, level=level, lure_type=lure_type)
        rig, frames = world.rig, length // divisor if mutation != "undivided" else length
        want = [(CAST_AT, world.game, world.caster)] + world.gate_log(world.lure, 0, 0, 1, 0, 1)[0] + [
            (ALIGN, world.lure, 1, 1), (LIST, world.game, world.lure, 0, 9), (PARTY, world.lure),
            (CALC, world.caster, RANGE_CALC, SKILL, level), (CALC, world.caster, LENGTH_CALC, SKILL, level),
            (ROW, difficulty)]
        if rig.log[:len(want)] != want or rig.called()[len(want):] != [WALK, PUT] or got != 1:
            return f"level {level} difficulty {difficulty}: {got} {rig.log}"
        game, mask, caster, got_radius, callback, context = world.walk
        words = struct.unpack("<7I", context)
        skill_rig.check((game, mask, caster, got_radius, callback) == (world.game, 2, world.caster, radius, CALLBACK),
                        f"walk {world.walk[:5]}")
        have = (words[0], words[1], words[4] & 0xff, words[5], words[6])
        need = (world.game, world.caster, lure_type, 0x777, frames)
        if have != need:
            return f"level {level} difficulty {difficulty}: context {have}, want {need}"
        put = world.put             # +4 unit, +8 skill, +0x10 length, +0x1c state, +0x20 end callback
        skill_rig.check((put[1], put[2], put[3], put[4], put[7], put[8])
                        == (world.lure, SKILL, level, frames, STATE, REMOVE), f"put {put}")
        skill_rig.check((rig.e.r32(world.caster + 0xc4), rig.e.r32(world.lure + 0xc4)) == (0x40, 0), "the caster's flag 0x40")
        cases += 1
    return cases


def check_gates(world, mutation=None):
    """The lure's gate (FUN_005c3b90's) and the walked unit's (FUN_005c3b30's): the same FUN_005c31f0."""
    cases = 0
    for align, dead, swaps, town, hostile in itertools.product((0, 1, 2), (0, 1), (0, 1), (0, 1), (0, 1)):
        answers = (align, dead, swaps, town, hostile)
        got = world.cast(0, 1, 300, 9, lure=answers)
        log, want = world.gate_log(world.lure, *answers, mutation=mutation)
        log = [(CAST_AT, world.game, world.caster)] + log
        if got != want or world.rig.log[:len(log)] != log or (not want and world.rig.log != log):
            return f"lure align {align} dead {dead} swaps {swaps} town {town} hostile {hostile}: {got} {world.rig.log}"
        for lure_type, kind in ((1, 2), (0, 1)):
            world.cast(0, 1, 300, 9, lure_type=lure_type)
            world.on_unit(*answers)
            log, want = world.gate_log(world.unit, *answers, mutation=mutation)
            if want:
                log += [(COMMAND, world.unit, kind if mutation != "always_kind_2" else 2, 0x777),
                        (EVENT, world.game, world.unit, 10, FRAME + 300, 0, 0)]
            if world.rig.log != log:
                return f"unit align {align} dead {dead} swaps {swaps} town {town} hostile {hostile}: {world.rig.log}"
            cases += 1
    return cases


def check_remove(world):
    """The state's end callback and what it undoes."""
    rig = world.rig
    rig.answers.update({OWNER: 0x1234})
    rig.run(REMOVE, 0, ecx=world.lure, edx=STATE)
    skill_rig.check(rig.log == [(ALIGN, world.lure, rig.log[0][2], 1), (STATE_OFF, world.lure, STATE, 0),
                                (OWNER, world.lure), (UNLIST, 0x1234, world.lure)]
                    and rig.log[0][2] & 0xff == 0, f"end callback: {rig.log}")
    return 1


def main():
    """Run the checks, print the frozen rows with --inc, or the mutants with --mutation-check."""
    skill_rig.usage("--mutation-check", "--inc")
    world = World()
    if "--inc" in sys.argv:
        print("// Stock game.exe 1.14d, FUN_005c31f0 as FUN_005c3b90 and FUN_005c3b30 call it; generated by tools/emu/necro_attract.py --inc.")
        print("// { align (0 evil, 1 neutral, 2 the caster's side), dead, AI swappable, in town, taken }")
        for align, dead, swaps in itertools.product((0, 1, 2), (0, 1), (0, 1)):
            hostile = int(align != 2)
            print(f"{{ {align}, {dead}, {swaps}, 0, {world.cast(0, 1, 300, 9, lure=(align, dead, swaps, 0, hostile))} }},")
        return
    counts = (check_guards(world), check_do(world), check_gates(world), check_remove(world))
    for count in counts:
        skill_rig.check(isinstance(count, int), count)
    print("ok: {} guard, {} do, {} gate, {} end cases".format(*counts))
    if "--mutation-check" in sys.argv:
        for mutation, sweep in (("undivided", check_do), ("allow_any_alignment", check_gates), ("allow_dead", check_gates),
                                ("ignore_swappable", check_gates), ("ignore_town", check_gates),
                                ("always_kind_2", check_gates)):
            caught = sweep(world, mutation)
            skill_rig.check(isinstance(caught, str), f"mutation {mutation} not caught")
            print(f"caught {mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()
