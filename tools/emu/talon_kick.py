# SPDX-License-Identifier: GPL-3.0-or-later
"""A Dragon Talon kick's hit record (FUN_005d5880), by game.exe's own code.

    export D2_MPQ_DIR=/path/to/d2 D2_PATCH_INSTALLER=/path/to/LODPatch_114d.exe
    uv run python talon_kick.py --mutation-check
    uv run python talon_kick.py inc 40 1 > ../../tests/talon_kick_cases.inc

Skills.txt row 255 of 1.14d's tables, its SrcDam byte varied. Hooked, with
their arguments checked: the skill's to-hit FUN_006449f0, stat 0x145
(FUN_00625480), the roll FUN_0057ec10, the kick's damage FUN_005d54b0 and the
record's store FUN_0057dbf0.

Checked: the to-hit is the skill's plus stat 0x145; on a hit, flags 0xc for
the knockback, ED Param1 + Param2 x (level - 1) (0 below level 1) before
FUN_005d54b0; hit or miss, record +0x60 = 1 and the store with SrcDam, 0x80
when it is 0. Not covered: the values the hooked calls compute.

A case line is `level hit ar knockback srcdam`; an answer is the calls in
order, then the record's flags, ED and +0x60 and the stored SrcDam.
"""
# gaps-runs: 0x5d5880
import random
import sys

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

import drlg

KICK, TALON = 0x5D5880, 255
MUTANTS = ("no_stat_tohit", "knockback_ignored", "ed_per_level", "damage_on_miss", "srcdam_as_is")


def need(cond, what):
    """Stop the run on something the reading doesn't expect."""
    if not cond:
        raise SystemExit(f"talon_kick: {what}")


class Game:
    """game.exe with its tables loaded, a unit and the hooks."""

    def __init__(self):
        """Read the row and plant the hooks."""
        e = self.e = drlg.boot()
        tables = e.r32(0x744304)
        self.row = e.r32(tables + 0xB98) + TALON * 0x23C
        self.par1, self.par2 = e.r32(self.row + 0x148), e.r32(self.row + 0x14C)
        self.game, self.unit, self.target = (e.alloc(0x200) for _ in range(3))
        self.now = {}

        def regs(e):
            """The call's ECX and EDX."""
            return e.mu.reg_read(UC_X86_REG_ECX), e.mu.reg_read(UC_X86_REG_EDX)

        def tohit(e):
            """FUN_006449f0."""
            need((e.arg(0), e.arg(1), e.arg(2)) == (self.unit, TALON, self.now["level"]), "to-hit args")
            return 100

        def stat(e):
            """FUN_00625480: stat 0x145."""
            need((e.arg(0), e.arg(1), e.arg(2)) == (self.unit, 0x145, 0), "stat args")
            return self.now["ar"]

        def roll(e):
            """FUN_0057ec10."""
            need(regs(e) == (self.game, self.unit) and (e.arg(0), e.arg(2)) == (self.target, 0), "roll args")
            self.now["calls"].append(f"roll:{e.arg(1)}")
            return self.now["hit"]

        def damage(e):
            """FUN_005d54b0."""
            need((e.arg(0), e.arg(2), e.arg(3), e.arg(4)) == (self.game, self.target, TALON, self.now["level"]), "damage args")
            self.now["calls"].append(f"damage:{e.r32(e.arg(1) + 0xC)}")
            return 0

        def store(e):
            """FUN_0057dbf0: the record kept."""
            need(regs(e) == (self.game, self.unit) and e.arg(0) == self.target, "store args")
            record = e.arg(1)
            self.now["calls"].append(f"store:{e.arg(2) & 0xFF}")
            self.now["record"] = (e.r16(record + 4), e.r32(record + 0xC), e.r32(record + 0x60))
            return 0

        e.hook(0x6449F0, tohit, 3)
        e.hook(0x625480, stat, 3)
        e.hook(0x57EC10, roll, 3)
        e.hook(0x5D54B0, damage, 5)
        e.hook(0x57DBF0, store, 3)

    def answer(self, line):
        """One FUN_005d5880 on a case line."""
        level, hit, ar, knockback, srcdam = map(int, line.split())
        e = self.e
        self.now = {"level": level, "hit": hit, "ar": ar, "calls": [], "record": None}
        e.mu.mem_write(self.row + 0x1A5, bytes([srcdam]))
        e.call(KICK, self.game, self.target, self.row, level, knockback, regs={"eax": self.unit, "edi": TALON})
        flags, ed, extra = self.now["record"]
        return " ".join(self.now["calls"] + [f"flags:{flags:x}", f"ed:{ed}", f"at60:{extra}"])


def model(line, par1, par2, mutant=None):
    """The reading: the roll, on a hit the knockback flags, ED and the damage; the store either way."""
    level, hit, ar, knockback, srcdam = map(int, line.split())
    calls = [f"roll:{100 + (0 if mutant == 'no_stat_tohit' else ar)}"]
    flags, ed = hit, 0
    if hit & 1 or mutant == "damage_on_miss":
        if knockback and mutant != "knockback_ignored":
            flags |= 0xC
        if level >= 1:
            ed = par1 + par2 * (level if mutant == "ed_per_level" else level - 1)
        calls.append(f"damage:{ed}")
    calls.append(f"store:{srcdam if srcdam or mutant == 'srcdam_as_is' else 0x80}")
    return " ".join(calls + [f"flags:{flags:x}", f"ed:{ed}", "at60:1"])


def gen(count, seed):
    """Levels about 1, 20 and over, hit or miss, stat 0x145, the knockback, SrcDam."""
    rng = random.Random(seed)
    for _ in range(count):
        yield " ".join(map(str, [rng.choice((0, 1, 2, 20, 25, 60)), int(rng.random() < 0.8), rng.choice((0, 50, 150)),
                                 rng.randrange(2), rng.choice((0, 0, 64))]))


def inc(count, seed):
    """The C++ test's frozen answers: the row, then each level's ED and SrcDam on the row's own SrcDam."""
    game = Game()
    srcdam = game.e.read(game.row + 0x1A5, 1)[0]
    print(f"// game.exe's FUN_005d5880 on row 255 (tools/emu/talon_kick.py inc {count} {seed}).")
    print(f"constexpr int kPar1 = {game.par1}, kPar2 = {game.par2}, kRowSrcDam = {srcdam};")
    print("// { level, the record's ED, the stored SrcDam }")
    print("constexpr KickCase kKickCases[] = {")
    for level in sorted({int(line.split()[0]) for line in gen(count, seed)} - {0}):
        answer = dict(word.split(":") for word in game.answer(f"{level} 1 0 0 {srcdam}").split())
        print(f"    {{ {level}, {answer['ed']}, {answer['store']} }},")
    print("};")


def mutation_check():
    """A baseline run against the reading, then each mutant must be caught."""
    game = Game()
    cases = list(gen(1000, 3))
    want = [model(c, game.par1, game.par2) for c in cases]
    got = [game.answer(case) for case in cases]
    wrong = [(c, g, w) for c, g, w in zip(cases, got, want) if g != w]
    need(not wrong, f"game.exe differs from the reading: {wrong[:3]}")
    print(f"ok: {len(cases)} Dragon Talon kicks (row 255: Param1 {game.par1}, Param2 {game.par2})")
    for mutant in MUTANTS:
        caught = sum(g != model(c, game.par1, game.par2, mutant) for g, c in zip(got, cases))
        need(caught, f"mutant {mutant} was not caught")
        print(f"caught: {mutant}: {caught} cases")


def main():
    """Run the command line's verb (the module docstring lists them)."""
    if sys.argv[1:] == ["--mutation-check"]:
        mutation_check()
    elif len(sys.argv) == 4 and sys.argv[1] == "inc":
        inc(int(sys.argv[2]), int(sys.argv[3]))
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()
