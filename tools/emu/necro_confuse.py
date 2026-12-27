# SPDX-License-Identifier: GPL-3.0-or-later
"""Confuse in game.exe 1.14d (SKILLS/SkillNec.cpp): its do, the walk's callback, the gate and the state's end.

Run: D2_MPQ_DIR=/path/to/d2 uv run python necro_confuse.py [--mutation-check] [--inc > ../../tests/necro_confuse_cases.inc]

# gaps-runs: FUN_005c3f20 FUN_005c3de0 FUN_005c3d50 FUN_005c3db0 FUN_005c37a0

FUN_005c3f20 (do 61; ECX game, EDX caster, skill, level) runs for real over a made-up Skills row: its guards, the
caster's +0xc4 |= 0x40, the calcs (FUN_00646ca0: aurarange +0x64, auralen +0x60), the divisor (FUN_005c37a0, real),
the passive stats (+0x56 / +0x6c) and the walk FUN_0056e780 (hooked: its arguments and the descriptor are kept).
FUN_005c3de0 then runs for real on each unit with that descriptor, FUN_005c3d50 (the gate) real too. Hooked: the
calcs, FUN_00611d30, FUN_0045c4f0, the walk, the gate's tests (FUN_006259b0 alignment, FUN_00554200 hostile,
FUN_005541b0 dead, FUN_0056e2f0 AI swappable), the stat scaler FUN_005c3540, the state put FUN_0056e970, the stat set
FUN_00627150, FUN_00623f50, the alignment FUN_005543b0, the unit list FUN_005b1990, FUN_00573090, the event
FUN_005417d0, and for the end callback FUN_00639db0, FUN_00554010, FUN_005b1a90. None of them is a random draw, and
no seed function is called.

`--inc` prints the gate's rows { align, dead, swappable, taken }.
"""
import itertools
import struct
import sys

import skill_rig

CONFUSE, CALLBACK, REMOVE = 0x5c3f20, 0x5c3de0, 0x5c3db0
CALC, ROW, STAT_ROW, WALK = 0x646ca0, 0x611d30, 0x45c4f0, 0x56e780
ALIGNMENT, HOSTILE, DEAD, SWAPS = 0x6259b0, 0x554200, 0x5541b0, 0x56e2f0
SCALE, PUT, SET, RERATE = 0x5c3540, 0x56e970, 0x627150, 0x623f50
ALIGN, LIST, COMMAND, EVENT = 0x5543b0, 0x5b1990, 0x573090, 0x5417d0
STATE_OFF, OWNER, UNLIST = 0x639db0, 0x554010, 0x5b1a90
SKILL, STATE = 81, 0x3b
RANGE_CALC, LENGTH_CALC, STAT_CALC = 0x1001, 0x1002, 0x1003
FRAME = 5000

HOOKS = {CALC: ("", 4), ROW: ("", 1), STAT_ROW: ("c", 0), WALK: ("cd", 4), ALIGNMENT: ("", 1), HOSTILE: ("cd", 1),
         DEAD: ("c", 0), SWAPS: ("cd", 0), SCALE: ("cd", 1), PUT: ("c", 0), SET: ("", 4), RERATE: ("", 3),
         ALIGN: ("cd", 1), LIST: ("cd", 2), COMMAND: ("cd", 1), EVENT: ("cd", 4), STATE_OFF: ("", 3),
         OWNER: ("c", 0), UNLIST: ("cd", 0)}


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
        rig.half(self.row + 0x56, -1)
        self.game, self.caster, self.unit = e.alloc(0x2000), e.alloc(0x200), e.alloc(0x200)
        e.w32(self.game + 0xa8, FRAME)
        e.w32(self.unit, 1)
        self.record, self.stat_row, self.node = e.alloc(0x100), e.alloc(0x20), e.alloc(0x40)
        self.walk = None
        self.put = None
        rig.answers[WALK] = self.keep_walk
        rig.answers[PUT] = self.keep_put

    def keep_walk(self, entry):
        """Read the walk's context while its pointer is live."""
        _, game, mask, caster, radius, callback, context = entry
        self.walk = (game, mask, caster, radius, callback, self.rig.e.read(context, 0x68))
        return 1

    def keep_put(self, entry):
        """Read what the state call was given while its pointer is live."""
        self.put = self.rig.words(entry[1], 9)
        return self.node if self.put_takes else 0

    def cast(self, difficulty, divisor, length, radius, stat=None, level=20, skill=SKILL):
        """Run the do once with the calcs' answers given."""
        rig, e = self.rig, self.rig.e
        e.w32(self.record + 0x1c, divisor)
        e.mu.mem_write(self.game + 0x6d, bytes([difficulty]))
        e.w32(self.caster + 0xc4, 0)
        rig.half(self.row + 0x56, -1 if stat is None else stat)
        rig.half(self.row + 0x58, -1)
        e.w32(self.row + 0x6c, STAT_CALC)
        e.mu.mem_write(self.stat_row + 5, b"\0")
        rig.answers.update({CALC: lambda c: {RANGE_CALC: radius, LENGTH_CALC: length, STAT_CALC: -30}[c[2]],
                            ROW: self.record, STAT_ROW: self.stat_row})
        self.walk = None
        result = rig.run(CONFUSE, skill, level, ecx=self.game, edx=self.caster)
        return result

    def on_unit(self, align, hostile, dead, swaps, put_takes=True):
        """Run the walk's callback on one unit."""
        rig = self.rig
        context = rig.e.put(self.walk[5])
        self.put_takes, self.put = put_takes, None
        rig.answers.update({ALIGNMENT: align, HOSTILE: hostile, DEAD: dead, SWAPS: swaps, SCALE: lambda c: c[3]})       # no resist stat: the value as it is
        return rig.run(CALLBACK, ecx=self.unit, edx=context)


def check_guards(world):
    """Cases the do refuses, with nothing done after."""
    rig, e, cases = world.rig, world.rig.e, 0
    for what, offset, value in (("state -1", 0x82, -1), ("state past States", 0x82, 0x100), ("aurastat1 -2", 0x54, -2),
                                ("aurastat1 past ItemStatCost", 0x54, 0x200)):
        good = struct.unpack("<h", e.read(world.row + offset, 2))[0]
        rig.half(world.row + offset, value)
        skill_rig.check(world.cast(0, 1, 250, 6) == 0 and rig.log == [] and e.r32(world.caster + 0xc4) == 0,
                        f"{what}: {rig.log}")
        rig.half(world.row + offset, good)
        cases += 1
    for skill in (-1, skill_rig.SKILLS):
        skill_rig.check(world.cast(0, 1, 250, 6, skill=skill & 0xffffffff) == 0 and rig.log == [], f"skill {skill}")
        cases += 1
    return cases


def check_do(world, mutation=None):
    """The do's walk context and state call against the reading."""
    cases = 0
    levels = ((1, 6, 250), (20, 25, 1200), (30, 35, 1700))           # ln12 6, 1; ln34 250, 50
    for (difficulty, divisor), (level, radius, length), stat in itertools.product(
            ((0, 1), (1, 2), (2, 4)), levels, (None, 31)):
        world.cast(difficulty, divisor, length, radius, stat=stat, level=level)
        game, mask, caster, got_radius, callback, context = world.walk
        want_length = length if mutation == "undivided" else length // divisor
        words = struct.unpack("<26I", context)
        skill_rig.check((game, mask, caster, got_radius, callback) == (world.game, 2, world.caster, radius, CALLBACK),
                        f"walk {world.walk[:5]}")
        got = (words[0], words[1], words[4], words[5], words[6])
        want = (world.game, world.caster, SKILL, level, want_length)
        if got != want:
            return f"level {level} difficulty {difficulty}: context {got}, want {want}"
        first = words[8]                                             # +0x20: the passive stat of +0x56
        skill_rig.check(first == (0xffffffff if stat is None else stat), f"stat slot {first:#x}")
        skill_rig.check(world.rig.e.r32(world.caster + 0xc4) == 0x40, "caster flag")
        cases += 1
    return cases


def check_callback(world, mutation=None):
    """The walk's callback on each kind of unit."""
    cases = 0
    for difficulty, divisor in ((0, 1), (2, 4)):
        world.cast(difficulty, divisor, 1200, 25, stat=31)
        length = 1200 // divisor
        for align, hostile, dead, swaps, put_takes in itertools.product((0, 1, 2), (0, 1), (0, 1), (0, 1), (0, 1)):
            got = world.on_unit(align, hostile, dead, swaps, put_takes)
            log = world.rig.log
            unit, game = world.unit, world.game
            want = [(ALIGNMENT, unit)]
            gate = align == 0 or mutation == "allow_any_alignment"
            if gate:
                want.append((HOSTILE, game, world.caster, unit))
                if hostile or mutation == "allow_friends":
                    want.append((DEAD, unit))
                    if not dead or mutation == "allow_dead":
                        want.append((SWAPS, unit, 0xb))
                        gate = bool(swaps) or mutation == "ignore_swappable"
                    else:
                        gate = False
                else:
                    gate = False
            took = gate and put_takes
            if gate:
                want += [(SCALE, unit, 0, 0), (PUT, log[len(want) + 1][1] if len(log) > len(want) + 1 else 0)]
                if took:
                    # slot 1 is +0x56's stat, slot 2 ends the list (-1), slots 3..5 are still 0: scaled, not set
                    want += [(SCALE, unit, 31, -30 & 0xffffffff), (SET, world.node, 31, -30 & 0xffffffff, 0)]
                    want += [(SCALE, unit, 0, 0)] * 3
                    want += [(ALIGN, unit, 1, 1), (LIST, game, unit, 0, 9), (COMMAND, unit, 3, 0),
                             (EVENT, game, unit, 10, FRAME + length, 0, 0)]
            if log != want or got != int(took):
                return f"align {align} hostile {hostile} dead {dead} swaps {swaps} put {put_takes}: {got} {log}"
            if took:
                put = world.put       # +4 unit, +8 skill, +0xc level, +0x10 length, +0x1c state, +0x20 end callback
                skill_rig.check((put[1], put[2], put[3], put[4], put[7], put[8])
                                == (unit, SKILL, 20, length, STATE, REMOVE), f"put {put}")
            cases += 1
    return cases


def check_remove(world):
    """The state's end callback and what it undoes."""
    rig = world.rig
    rig.answers.update({OWNER: 0x1234})
    rig.run(REMOVE, 0, ecx=world.unit, edx=STATE)
    skill_rig.check(rig.log == [(ALIGN, world.unit, rig.log[0][2], 1), (STATE_OFF, world.unit, STATE, 0),
                                (OWNER, world.unit), (UNLIST, 0x1234, world.unit)]
                    and rig.log[0][2] & 0xff == 0, f"end callback: {rig.log}")
    return 1


def main():
    """Run the checks, print the frozen rows with --inc, or the mutants with --mutation-check."""
    skill_rig.usage("--mutation-check", "--inc")
    world = World()
    if "--inc" in sys.argv:
        print("// Stock game.exe 1.14d, FUN_005c3f20 -> FUN_005c3de0 / FUN_005c3d50; generated by tools/emu/necro_confuse.py --inc.")
        print("// { align (0 evil, 1 neutral, 2 the caster's side), dead, AI swappable, taken }")
        world.cast(0, 1, 250, 6)
        for align, dead, swaps in itertools.product((0, 1, 2), (0, 1), (0, 1)):
            print(f"{{ {align}, {dead}, {swaps}, {world.on_unit(align, int(align != 2), dead, swaps)} }},")
        return
    counts = (check_guards(world), check_do(world), check_callback(world), check_remove(world))
    for count in counts:
        skill_rig.check(isinstance(count, int), count)
    print("ok: {} guard, {} do, {} callback, {} end cases".format(*counts))
    if "--mutation-check" in sys.argv:
        for mutation, sweep in (("undivided", check_do), ("allow_any_alignment", check_callback),
                                ("allow_friends", check_callback), ("allow_dead", check_callback),
                                ("ignore_swappable", check_callback)):
            caught = sweep(world, mutation)
            skill_rig.check(isinstance(caught, str), f"mutation {mutation} not caught")
            print(f"caught {mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()
