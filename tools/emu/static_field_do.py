# SPDX-License-Identifier: GPL-3.0-or-later
"""What Static Field's do hands its area walk (FUN_005c9800), by game.exe's own code.

    uv run python static_field_do.py --mutation-check
    uv run python static_field_do.py inc > ../../tests/static_field_do_cases.inc

A planted Skills row (nothing loaded from the MPQs). FUN_005c9800 runs whole. Hooked: the DifficultyLevels row
(FUN_00611d30: its StaticFieldMin, +0x40), the calcs (FUN_00646ca0, one answer a row field: calc1 +0x138, calc2
+0x13c, aurarangecalc +0x64), the element's length (FUN_00644f20) and the area walk FUN_0056b7e0, which records
the radius, the filter and the parameter block the per-unit callback FUN_005c96a0 reads (static_field.py).

A case line is `expansion difficulty calc1 calc2 radius`, then what the walk was given: `radius calc1 calc2 floor`
(calc2 the least damage in 256ths, floor in % of max life; StaticFieldMin 0 / 33 / 50 by difficulty).
"""
# gaps-runs: 005c9800
import random
import sys

from unicorn.x86_const import UC_X86_REG_EIP

import emu

DO = 0x5C9800
ROW, SKILL_ID, LEVEL, FILTER, ETYPE, LENGTH = 0x23C, 0, 7, 0x8783, 2, 25
MINIMUM = (0, 33, 50)
MUTANTS = {
    "floor_without_expansion": (0x5C9886, "7409", "9090"),
    "calc1_and_calc2_swapped": (0x5C9853, "3c010000", "38010000"),
    "radius_from_calc1": (0x5C98B1, "64", "38"),
}


def need(cond, what):
    """Stop the run on something the reading doesn't expect."""
    if not cond:
        raise SystemExit(f"static_field_do: {what}")


class Game:
    """game.exe with one planted skill row and a difficulty row."""

    def __init__(self):
        """Plant the tables and the hooks."""
        e = self.e = emu.Emu()
        tables = e.alloc(0x1000)
        e.w32(0x744304, tables)
        self.row = e.alloc(ROW)
        e.w32(tables + 0xB98, self.row)
        e.w32(tables + 0xBA0, 1)
        self.game, self.unit, self.levels = (e.alloc(0x200) for _ in range(3))
        self.now, self.walked = {}, None

        def difficulty(e):
            """FUN_00611d30(difficulty)."""
            need(e.arg(0) == self.now["difficulty"], "difficulty")
            e.w32(self.levels + 0x40, MINIMUM[e.arg(0)])
            return self.levels

        def calc(e):
            """FUN_00646ca0(unit, calc, skill, level), by the calc's offset in the row."""
            need((e.arg(0), e.arg(2), e.arg(3)) == (self.unit, SKILL_ID, LEVEL), "calc args")
            return self.now.get(e.arg(1), 0)              # a field that is not a calc: 0

        def walk(e):
            """FUN_0056b7e0(ECX game, EDX unit; x, y, radius, filter, callback, params, 0, file, line)."""
            params = e.arg(5)
            need(e.arg(4) == 0x5C96A0 and e.arg(0) == 0 and e.arg(1) == 0, "walk args")
            need(e.arg(3) == FILTER, "the walk's filter is aurafilter")
            need((e.r32(params + 0xC), e.r32(params + 0x10)) == (LENGTH, ETYPE), "length and element")
            self.walked = (e.arg(2), e.r32(params + 4), e.r32(params), e.r32(params + 8))
            return 0

        e.hook(0x611D30, difficulty, 1)
        e.hook(0x646CA0, calc, 4)
        e.hook(0x644F20, lambda e: LENGTH, 4)
        e.hook(0x56B7E0, walk, 9)

    def patch(self, mutant):
        """Change game.exe's bytes for a mutant; returns the undo."""
        addr, old, new = MUTANTS[mutant]
        old, new = bytes.fromhex(old), bytes.fromhex(new)
        need(self.e.read(addr, len(old)) == old, f"{mutant}: bytes at {addr:x} are {self.e.read(addr, len(old)).hex()}")

        def write(data):
            self.e.mu.mem_write(addr, data)
            self.e.mu.ctl_remove_cache(addr, addr + len(data))

        write(new)
        return lambda: write(old)

    def cast(self, case):
        """(radius, calc1, calc2, floor) as the walk got them."""
        expansion, difficulty, calc1, calc2, radius = case
        e, row = self.e, self.row
        e.mu.mem_write(row, bytes(ROW))
        for offset, pointer in ((0x138, 0x1001), (0x13C, 0x1002), (0x64, 0x1003)):
            e.w32(row + offset, pointer)
        e.w32(row + 0x50, FILTER)
        e.mu.mem_write(row + 0x1DC, bytes([ETYPE]))
        e.mu.mem_write(self.game + 0x6D, bytes([difficulty]))
        e.w32(self.game + 0x70, expansion)
        self.now = {"difficulty": difficulty, 0x1001: calc1, 0x1002: calc2, 0x1003: radius}
        self.walked = None
        done = e.call(DO, SKILL_ID, LEVEL, ecx=self.game, edx=self.unit, limit=100_000)
        need(e.mu.reg_read(UC_X86_REG_EIP) == emu.RET_MAGIC and done == 1 and self.walked, "the do did not walk")
        return self.walked


def model(case):
    """The reading: aurarangecalc, calc1 and calc2 as they are, the floor only in an expansion game."""
    expansion, difficulty, calc1, calc2, radius = case
    return radius, calc1, calc2, MINIMUM[difficulty] if expansion else 0


def cases(count, seed):
    """Every game kind and difficulty, then random calcs; the radius 0 to 20 subtiles."""
    out = [(expansion, difficulty, 25, 0, radius) for expansion in (0, 1) for difficulty in range(3)
           for radius in (0, 1, 5, 12, 20)]
    rand = random.Random(seed)
    while len(out) < count:
        out.append((rand.randrange(2), rand.randrange(3), rand.choice((25, rand.randrange(101))),
                    rand.choice((0, rand.randrange(5000))), rand.randrange(21)))
    return out


def main():
    """Check the reading, then its mutants; or print the test's cases."""
    game = Game()
    if "inc" in sys.argv[1:]:
        print("// Stock game.exe 1.14d, FUN_005c9800 (Static Field's do); generated by tools/emu/static_field_do.py.")
        print("// expansion, difficulty, calc1, calc2, aurarangecalc, then the walk's radius, calc1, calc2, floor")
        for case in cases(150, 20261231):
            print("    { " + ", ".join(str(v) for v in case + game.cast(case)) + " },")
        return
    all_cases = cases(2000, 1)

    def differ():
        return sum(game.cast(case) != model(case) for case in all_cases)

    wrong = differ()
    need(wrong == 0, f"{wrong} of {len(all_cases)} cases differ")
    print(f"ok: {len(all_cases)} FUN_005c9800 casts as the reading says")
    if "--mutation-check" in sys.argv[1:]:
        for mutant in MUTANTS:
            undo = game.patch(mutant)
            caught = differ()
            undo()
            need(caught > 0, f"mutant {mutant} not caught")
            print(f"ok: mutant {mutant} caught ({caught} cases)")


if __name__ == "__main__":
    main()
