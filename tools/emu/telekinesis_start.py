# SPDX-License-Identifier: GPL-3.0-or-later
"""Telekinesis's (and Dragon Flight's) start, srvstfunc 12 (FUN_005c9030), run by game.exe's own code.

    export D2_MPQ_DIR=/path/to/d2 D2_PATCH_INSTALLER=/path/to/LODPatch_114d.exe
    uv run python telekinesis_start.py --mutation-check
    uv run python telekinesis_start.py inc > ../../tests/telekinesis_start_cases.inc

The unit's target (FUN_00553540), both units' path x / y (FUN_006488c0 / FUN_00648900), their rooms
(FUN_00620bb0), the town test (FUN_0061ab00), hostility (FUN_00554200) are hooked. FUN_00646ca0 runs for real
on Telekinesis's own aurarangecalc (+0x64, par1) and the squared distance (FUN_006492a0) for real; the random
cases answer FUN_00646ca0 with their range.

A case line is `type dx dy range hostile town caster_town ok`: the target's unit type, its offset from the
caster in subtiles, and whether the start takes it.

Not covered: the do (FUN_005c98f0), Dragon Flight's own do, the mana cost FUN_0056f640 pays after a start.
"""
# gaps-runs: 005c9030
import random
import sys

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EIP

import drlg
import emu

START = 0x5C9030
TELEKINESIS = 43
CASTER_AT = (500, 700)                                 # any subtile: only the offset counts
MUTANTS = ("strict_range", "square_reach", "no_hostility", "object_needs_hostile", "town_ignored")


def need(cond, what):
    """Stop the run on something the reading doesn't expect."""
    if not cond:
        raise SystemExit(f"telekinesis_start: {what}")


class Game:
    """game.exe with its tables loaded, a caster, a target and the callees hooked."""

    def __init__(self):
        """Plant the hooks."""
        e = self.e = drlg.boot()
        tables = e.r32(0x744304)
        need(e.r32(tables + 0xBA0) > TELEKINESIS, "tables not loaded")
        row = e.r32(tables + 0xB98) + TELEKINESIS * 0x23C
        self.calc_at = e.r32(row + 0x64)
        self.game, self.caster, self.target, self.caster_path, self.target_path = (e.alloc(0x200) for _ in range(5))
        self.now = {}

        def regs(e):
            """ECX and EDX."""
            return e.mu.reg_read(UC_X86_REG_ECX), e.mu.reg_read(UC_X86_REG_EDX)

        def target(e):
            """FUN_00553540: the unit's target."""
            need((e.arg(0), e.arg(1)) == (self.game, self.caster), "target args")
            return self.target if self.now["has_target"] else 0

        def coordinate(axis):
            """A path getter."""
            def run(e):
                """The path's x or y."""
                path = e.arg(0)
                need(path in (self.caster_path, self.target_path), "path")
                return (CASTER_AT[axis] + (self.now["offset"][axis] if path == self.target_path else 0)) & 0xFFFFFFFF
            return run

        def room(e):
            """FUN_00620bb0: a unit's room."""
            need(e.arg(0) in (self.caster, self.target), "room of")
            return 0x1111 if e.arg(0) == self.caster else 0x2222

        def town(e):
            """FUN_0061ab00: whether a room is a town's."""
            return int(self.now["caster_town"] if e.arg(0) == 0x1111 else self.now["town"])

        def hostile(e):
            """FUN_00554200(ECX game, EDX caster; target)."""
            need(regs(e) == (self.game, self.caster) and e.arg(0) == self.target, "hostility args")
            return int(self.now["hostile"])

        e.hook(0x553540, target, 2)
        e.hook(0x6488C0, coordinate(0), 1)
        e.hook(0x648900, coordinate(1), 1)
        e.hook(0x620BB0, room, 1)
        e.hook(0x61AB00, town, 1)
        e.hook(0x554200, hostile, 1)

    def start(self, case, real_range=False):
        """One start: its return."""
        kind, dx, dy, reach, hostile, town, caster_town = case
        e = self.e
        e.mu.mem_write(self.caster, bytes(0x200))
        e.mu.mem_write(self.target, bytes(0x200))
        e.w32(self.target, kind)
        for unit, path in ((self.caster, self.caster_path), (self.target, self.target_path)):
            e.w32(unit + 0x2C, path)
        if kind in (2, 4, 5):                          # a static path: x, y in the path itself
            e.w32(self.target_path + 0xC, CASTER_AT[0] + dx)
            e.w32(self.target_path + 0x10, CASTER_AT[1] + dy)
        self.now = {"has_target": True, "offset": (dx, dy), "hostile": hostile, "town": town, "caster_town": caster_town}
        if not real_range:
            def calc(e):
                """FUN_00646ca0: the range."""
                need((e.arg(0), e.arg(1), e.arg(2), e.arg(3)) == (self.caster, self.calc_at, TELEKINESIS, 1), "calc args")
                return reach
            e.hook(0x646CA0, calc, 4)
        done = e.call(START, TELEKINESIS, 1, ecx=self.game, edx=self.caster, limit=2_000_000)
        need(e.mu.reg_read(UC_X86_REG_EIP) == emu.RET_MAGIC, "the start did not return")
        return done

    def no_target(self):
        """With no target the start fails."""
        self.now = {"has_target": False}
        need(self.e.call(START, TELEKINESIS, 1, ecx=self.game, edx=self.caster, limit=2_000_000) == 0, "no target taken")


def model(case, mutant=None):
    """The reading of FUN_005c9030."""
    kind, dx, dy, reach, hostile, town, caster_town = case
    apart = max(abs(dx), abs(dy)) ** 2 if mutant == "square_reach" else dx * dx + dy * dy
    if apart > reach * reach or (mutant == "strict_range" and apart == reach * reach):
        return 0
    if kind > 1 and mutant != "object_needs_hostile":
        return 1
    if not hostile and mutant != "no_hostility":
        return 0
    return int(mutant == "town_ignored" or not (town or caster_town))


def cases():
    """The range's edges at the row's 25, then random offsets and states."""
    for kind in (0, 1, 2, 4):
        for dx, dy in ((0, 0), (25, 0), (26, 0), (0, -25), (0, -26), (15, 20), (-20, -15), (16, 20), (18, 18), (-17, 19)):
            yield kind, dx, dy, 25, 1, 0, 0
    for kind in (0, 1, 2):
        for hostile, town, caster_town in ((0, 0, 0), (1, 1, 0), (1, 0, 1), (0, 1, 1)):
            yield kind, 3, 4, 25, hostile, town, caster_town
    rand = random.Random(12)
    for _ in range(1500):
        yield (rand.choice((0, 1, 1, 2, 4)), rand.randrange(-45, 46), rand.randrange(-45, 46), rand.choice((12, 25, 25, 35)),
               int(rand.random() < 0.8), int(rand.random() < 0.1), int(rand.random() < 0.1))


def main():
    """Check the reading, then its mutants; or print the test's cases."""
    game = Game()
    fixed = [case for case in cases()][:52]
    # The row's own range first, before the hook replaces the calc.
    for case in fixed:
        need(game.start(case, real_range=True) == model(case), f"row range: {case}")
    if "inc" in sys.argv[1:]:
        print("// Stock game.exe 1.14d, FUN_005c9030 (srvstfunc 12) on Telekinesis's row; generated by tools/emu/telekinesis_start.py.")
        print("// target type, dx, dy (subtiles from the caster), range, hostile, target in town, caster in town, taken")
        for case in fixed:
            print("    { " + ", ".join(str(value) for value in (*case, game.start(case, real_range=True))) + " },")
        return
    game.no_target()
    everything = list(cases())
    results = [game.start(case) for case in everything]
    differ = sum(result != model(case) for case, result in zip(everything, results, strict=True))
    need(differ == 0, f"{differ} of {len(everything)} cases differ")
    print(f"ok: {len(fixed)} starts on the row's range and {len(everything)} more as the reading says")
    if "--mutation-check" in sys.argv[1:]:
        for mutant in MUTANTS:
            caught = sum(result != model(case, mutant) for case, result in zip(everything, results, strict=True))
            need(caught > 0, f"mutant {mutant} not caught")
            print(f"ok: mutant {mutant} caught ({caught} cases)")


if __name__ == "__main__":
    main()
