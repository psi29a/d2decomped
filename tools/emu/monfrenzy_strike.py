# SPDX-License-Identifier: GPL-3.0-or-later
"""MonFrenzy's strike (srvdofunc 109's blow, FUN_005cddd0), run by game.exe's own code.

    export D2_MPQ_DIR=/path/to/d2 D2_PATCH_INSTALLER=/path/to/LODPatch_114d.exe
    uv run python monfrenzy_strike.py --mutation-check
    uv run python monfrenzy_strike.py inc > ../../tests/monfrenzy_tohit_cases.inc

The skill rows are the game's own tables (MonFrenzy, BloodLordFrenzy), then the same row with other ToHit /
LevToHit values; FUN_006449f0 (the to-hit) runs for real. The roll (FUN_0057ec10), calc2 (FUN_00646ca0), the
element (FUN_0056e0c0), the record's apply (FUN_0057dbf0), FUN_00620c10, FUN_0057d4f0 and the skill node
(FUN_00620250, none) are hooked and their arguments checked.

A case line is `tohit levtohit level bonus`: the points the strike adds to the roll's rating.

Not covered: what the hooked functions do, FUN_005cdf10 around it (the state FUN_005d8c70 puts on).
"""
# gaps-runs: 005cddd0
import random
import sys

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EIP

import drlg
import emu

STRIKE = 0x5CDDD0
ROWS = (215, 328)                                      # MonFrenzy, BloodLordFrenzy
MUTANTS = ("no_bonus", "level_from_zero", "calc1_not_calc2", "srcdam_of_row", "flags_on_miss")


def need(cond, what):
    """Stop the run on something the reading doesn't expect."""
    if not cond:
        raise SystemExit(f"monfrenzy_strike: {what}")


class Game:
    """game.exe with its tables loaded and the strike's callees hooked."""

    def __init__(self):
        """Plant the hooks."""
        e = self.e = drlg.boot()
        tables = e.r32(0x744304)
        need(e.r32(tables + 0xBA0) > max(ROWS), "tables not loaded")
        self.rows = {skill: e.r32(tables + 0xB98) + skill * 0x23C for skill in ROWS}
        self.game, self.unit, self.target = (e.alloc(0x200) for _ in range(3))
        self.now = {}

        def regs(e):
            """ECX and EDX."""
            return e.mu.reg_read(UC_X86_REG_ECX), e.mu.reg_read(UC_X86_REG_EDX)

        def set_target(e):
            """FUN_00620c10: the unit's target."""
            need((e.arg(0), e.arg(1)) == (self.unit, self.target), "set target args")
            return 0

        def to_hit(e):
            """FUN_0057ec10(ECX game, EDX unit; target, bonus, 0)."""
            need(regs(e) == (self.game, self.unit) and (e.arg(0), e.arg(2)) == (self.target, 0), "to-hit args")
            self.now["bonus"] = e.arg(1)
            return self.now["hit"]

        def calc(e):
            """FUN_00646ca0: the row's calc2 (+0x13c), not calc1."""
            row = self.rows[self.now["skill"]]
            need((e.arg(0), e.arg(1), e.arg(2), e.arg(3)) == (self.unit, e.r32(row + 0x13C), self.now["skill"], self.now["level"]), "calc args")
            return 33

        def element(e):
            """FUN_0056e0c0: the skill's element."""
            need((e.arg(0), e.arg(1)) == (self.now["skill"], self.now["level"]) and regs(e)[1] != 0, "element args")
            self.now["elements"] += 1
            return 0

        def apply(e):
            """FUN_0057dbf0(ECX game, EDX unit; target, record, src damage)."""
            need(regs(e) == (self.game, self.unit) and e.arg(0) == self.target, "apply args")
            record = e.arg(1)
            self.now["record"] = (e.r32(record + 4) & 0xFFFF, e.r32(record), e.r32(record + 0xC), e.r32(record + 0x60), e.arg(2))
            return 0

        def landed(e):
            """FUN_0057d4f0(ECX game, EDX unit; target, 0)."""
            need(regs(e) == (self.game, self.unit) and (e.arg(0), e.arg(1)) == (self.target, 0), "resolve args")
            return 0

        e.hook(0x620C10, set_target, 2)
        e.hook(0x57EC10, to_hit, 3)
        e.hook(0x646CA0, calc, 4)
        e.hook(0x56E0C0, element, 2)
        e.hook(0x57DBF0, apply, 3)
        e.hook(0x57D4F0, landed, 2)
        e.hook(0x620250, lambda e: 0, 1)

    def strike(self, skill, level, hit, tohit=None, levtohit=None):
        """One strike: the bonus the roll got and the record (+4, +0, +0xc, +0x60, src damage)."""
        e = self.e
        row = self.rows[skill]
        saved = e.read(row + 0x198, 8)
        saved_srcdam = e.read(row + 0x1A5, 1)
        if tohit is not None:
            e.w32(row + 0x198, tohit)
            e.w32(row + 0x19C, levtohit)
            e.mu.mem_write(row + 0x1A5, bytes([50]))   # its SrcDam, not the game's 128: the strike must not read it
        e.mu.mem_write(self.unit, bytes(0x200))
        e.view("unit", self.unit).type = 1
        self.now = {"skill": skill, "level": level, "hit": hit, "elements": 0}
        done = e.call(STRIKE, self.target, skill, level, ecx=self.game, edx=self.unit, limit=2_000_000)
        need(e.mu.reg_read(UC_X86_REG_EIP) == emu.RET_MAGIC and done == 1, "the strike did not return 1")
        e.mu.mem_write(row + 0x198, saved)
        e.mu.mem_write(row + 0x1A5, saved_srcdam)
        return self.now["bonus"], self.now["record"], self.now["elements"]

    def row_values(self, skill):
        """The row's ToHit and LevToHit (+0x198, +0x19c)."""
        return self.e.r32(self.rows[skill] + 0x198), self.e.r32(self.rows[skill] + 0x19C)


def model(tohit, levtohit, level, hit, row_flags, mutant=None):
    """The reading: (bonus, record, element calls)."""
    steps = level if mutant == "level_from_zero" else level - 1
    bonus = 0 if mutant == "no_bonus" else (tohit + levtohit * steps) & 0xFFFFFFFF
    result_flags, hit_flags, hit_class, srcdam = row_flags
    landed = hit & 1 or mutant == "flags_on_miss"
    record = (hit | (result_flags if landed else 0), hit_flags if landed else 0,
              (0 if mutant == "calc1_not_calc2" else 33) if landed else 0, hit_class if landed else 0,
              srcdam if mutant == "srcdam_of_row" else 0x80)
    return bonus, record, int(bool(landed))


def cases(game):
    """The two rows at every level 1..30, then other ToHit / LevToHit values."""
    rand = random.Random(109)
    for skill in ROWS:
        for level in range(1, 31):
            yield skill, level, level & 1, None, None
    for _ in range(300):
        yield rand.choice(ROWS), rand.randrange(1, 61), rand.randrange(2), rand.randrange(0, 200), rand.randrange(0, 40)


def check(game, mutant=None):
    """How many cases differ from the model."""
    differ = 0
    for skill, level, hit, tohit, levtohit in cases(game):
        row = game.rows[skill]
        read = lambda offset, size, row=row: int.from_bytes(game.e.read(row + offset, size), "little")
        flags = (read(0x12E, 2), read(0x130, 4), read(0x134, 4), 50 if tohit is not None else read(0x1A5, 1))
        base, per = (tohit, levtohit) if tohit is not None else game.row_values(skill)
        differ += game.strike(skill, level, hit, tohit, levtohit) != model(base, per, level, hit, flags, mutant)
    return differ


def frozen(game):
    """The test's case lines."""
    print("// Stock game.exe 1.14d, FUN_005cddd0 (MonFrenzy's strike); generated by tools/emu/monfrenzy_strike.py.")
    print("// tohit, levtohit, level, the bonus its roll gets")
    for skill in ROWS:
        base, per = game.row_values(skill)
        for level in (1, 2, 3, 5, 9):
            bonus = game.strike(skill, level, 1)[0]
            print(f"    {{ {base}, {per}, {level}, {bonus} }},")
    for tohit, levtohit, level in ((0, 7, 4), (25, 0, 6), (120, 35, 12)):
        print(f"    {{ {tohit}, {levtohit}, {level}, {game.strike(ROWS[0], level, 1, tohit, levtohit)[0]} }},")


def main():
    """Check the reading, then its mutants; or print the test's cases."""
    game = Game()
    if "inc" in sys.argv[1:]:
        frozen(game)
        return
    total = sum(1 for _ in cases(game))
    differ = check(game)
    need(differ == 0, f"{differ} of {total} cases differ")
    print(f"ok: {total} FUN_005cddd0 strikes as the reading says")
    if "--mutation-check" in sys.argv[1:]:
        for mutant in MUTANTS:
            caught = check(game, mutant)
            need(caught > 0, f"mutant {mutant} not caught")
            print(f"ok: mutant {mutant} caught ({caught} cases)")


if __name__ == "__main__":
    main()
