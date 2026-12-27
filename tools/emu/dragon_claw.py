# SPDX-License-Identifier: GPL-3.0-or-later
"""Dragon Claw's do (FUN_005d6340 with FUN_005d6200), by game.exe's own code.

    export D2_MPQ_DIR=/path/to/d2 D2_PATCH_INSTALLER=/path/to/LODPatch_114d.exe
    uv run python dragon_claw.py --mutation-check

Skills.txt row 260 of 1.14d's tables. Hooked, with their arguments checked:
the target FUN_00553540, the skill's to-hit FUN_006449f0, stat 0x145
(FUN_00625480), the roll FUN_0057ec10, the charges' damage (FUN_005d3ac0,
FUN_005d3ba0), the calcs FUN_00646ca0, the element FUN_0056e0c0, the weapon's
share FUN_0057b7d0, the record's store and read (FUN_0057dbf0, FUN_0057d690),
the release FUN_005d5220 and the blow FUN_0057d4f0.

Checked: nothing without a target; the to-hit is the skill's plus stat 0x145;
on a hit the calls' order and ED calc1 (the row's EType is 0: no element or
conversion); the release runs before the blow; unit flag +0xc4 0x40 by the sequence event's parity. Not
covered: the values the hooked calls compute.

A case line is `lvl target hit ar calc1 calc4 event`; an answer is the calls in
order, then the ED, the conversion element and the unit's flags.
"""
# gaps-runs: 0x5d6340 0x5d6200
import random
import sys

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

import drlg

DO, CLAW = 0x5D6340, 260
MUTANTS = ("release_after_blow", "no_stat_tohit", "charges_on_miss", "flag_parity")


def need(cond, what):
    """Stop the run on something the reading doesn't expect."""
    if not cond:
        raise SystemExit(f"dragon_claw: {what}")


class Game:
    """game.exe with its tables loaded, a unit and the hooks."""

    def __init__(self):
        """Read the row and plant the hooks."""
        e = self.e = drlg.boot()
        tables = e.r32(0x744304)
        row = e.r32(tables + 0xB98) + CLAW * 0x23C
        self.calc1, self.calc4 = e.r32(row + 0x138), e.r32(row + 0x144)
        self.etype, self.srcdam = e.read(row + 0x1DC, 1)[0], e.read(row + 0x1A5, 1)[0]
        self.game, self.unit, self.target = (e.alloc(0x200) for _ in range(3))
        self.kept = e.alloc(0x80)
        self.now = {}

        def regs(e):
            """The call's ECX and EDX."""
            return e.mu.reg_read(UC_X86_REG_ECX), e.mu.reg_read(UC_X86_REG_EDX)

        def note(text):
            """One call, kept."""
            self.now["calls"].append(text)

        def target(e):
            """FUN_00553540."""
            need((e.arg(0), e.arg(1)) == (self.game, self.unit), "target args")
            return self.target if self.now["target"] else 0

        def tohit(e):
            """FUN_006449f0."""
            need((e.arg(0), e.arg(1), e.arg(2)) == (self.unit, CLAW, self.now["lvl"]), "to-hit args")
            return 100

        def stat(e):
            """FUN_00625480: stat 0x145."""
            need((e.arg(0), e.arg(1), e.arg(2)) == (self.unit, 0x145, 0), "stat args")
            return self.now["ar"]

        def roll(e):
            """FUN_0057ec10."""
            need(regs(e) == (self.game, self.unit) and (e.arg(0), e.arg(2)) == (self.target, 0), "roll args")
            note(f"roll:{e.arg(1)}")
            return self.now["hit"]

        def charges(name):
            """FUN_005d3ac0 / FUN_005d3ba0."""
            def run(e):
                """The record, noted."""
                need(regs(e)[0] == self.unit, "charges unit")
                need(e.read(regs(e)[1], 1)[0] & 2, "record flag 2")
                note(name)
                return 0
            return run

        def calc(e):
            """FUN_00646ca0: calc1 or calc4."""
            need((e.arg(0), e.arg(2), e.arg(3)) == (self.unit, CLAW, self.now["lvl"]), "calc args")
            need(e.arg(1) in (self.calc1, self.calc4), f"calc offset {e.arg(1):x}")
            return self.now["calc1" if e.arg(1) == self.calc1 else "calc4"] & 0xFFFFFFFF

        def element(e):
            """FUN_0056e0c0."""
            need(regs(e)[0] == self.unit and (e.arg(0), e.arg(1)) == (CLAW, self.now["lvl"]), "element args")
            note("element")
            return 0

        def weapon(e):
            """FUN_0057b7d0."""
            need(regs(e) == (self.game, self.unit) and (e.arg(0), e.arg(2), e.arg(3) & 0xFF) == (self.target, 0, self.srcdam), "weapon args")
            note("weapon")
            return 0

        def store(e):
            """FUN_0057dbf0: the record, its ED and conversion kept."""
            need(regs(e) == (self.game, self.unit) and e.arg(0) == self.target and e.arg(2) == 0x80, "store args")
            record = e.arg(1)
            self.now["ed"], self.now["conv"] = e.r32(record + 0xC), e.read(record + 0x65, 1)[0]
            note("store")
            return 0

        def read(e):
            """FUN_0057d690."""
            need(regs(e) == (self.unit, self.target), "read args")
            return self.kept

        def release(e):
            """FUN_005d5220."""
            need(regs(e) == (self.game, self.unit) and e.arg(0) == self.kept, "release args")
            note("release")
            return 0

        def blow(e):
            """FUN_0057d4f0."""
            need(regs(e) == (self.game, self.unit) and (e.arg(0), e.arg(1)) == (self.target, 0), "blow args")
            note("blow")
            return 0

        e.hook(0x553540, target, 2)
        e.hook(0x6449F0, tohit, 3)
        e.hook(0x625480, stat, 3)
        e.hook(0x57EC10, roll, 3)
        e.hook(0x5D3AC0, charges("before"), 0)
        e.hook(0x646CA0, calc, 4)
        e.hook(0x56E0C0, element, 2)
        e.hook(0x57B7D0, weapon, 4)
        e.hook(0x5D3BA0, charges("after"), 0)
        e.hook(0x57DBF0, store, 3)
        e.hook(0x57D690, read, 0)
        e.hook(0x5D5220, release, 1)
        e.hook(0x57D4F0, blow, 2)

    def answer(self, line):
        """One FUN_005d6340 on a case line."""
        lvl, target, hit, ar, calc1, calc4, event = map(int, line.split())
        e = self.e
        self.now = {"lvl": lvl, "target": target, "hit": hit, "ar": ar, "calc1": calc1, "calc4": calc4, "calls": [], "ed": 0, "conv": 0}
        e.w32(self.unit + 0x38, event << 8)
        e.w32(self.unit + 0xC4, 0x10)
        e.call(DO, CLAW, lvl, ecx=self.game, edx=self.unit)
        return " ".join(self.now["calls"] + [f"ed:{self.now['ed']}", f"conv:{self.now['conv']}", f"flags:{e.r32(self.unit + 0xC4):x}"])


def model(line, etype, mutant=None):
    """The reading: the roll, on a hit the charges round the skill's own damage, store, release, blow."""
    _lvl, target, hit, ar, calc1, calc4, event = map(int, line.split())
    calls, ed, conv, flags = [], 0, 0, 0x10
    if target:
        calls = [f"roll:{100 + (0 if mutant == 'no_stat_tohit' else ar)}"]
        if hit & 1 or mutant == "charges_on_miss":
            calls += ["before"] + (["element"] if etype else []) + ["weapon", "after"]
            ed = calc1
            conv = etype if etype and calc4 > 0 else 0
        calls += ["store"] + (["blow", "release"] if mutant == "release_after_blow" else ["release", "blow"])
        odd = bool(event & 1) != (mutant == "flag_parity")
        flags = flags | 0x40 if odd else flags
    return " ".join(calls + [f"ed:{ed}", f"conv:{conv}", f"flags:{flags:x}"])


def gen(count, seed):
    """Hit or miss, target or none, stat 0x145."""
    rng = random.Random(seed)
    for _ in range(count):
        yield " ".join(map(str, [rng.choice((1, 20, 25)), int(rng.random() < 0.85), rng.randrange(2), rng.choice((0, 50, 150)),
                                 rng.choice((0, 40, 300)), rng.choice((0, 0, 30)), rng.randrange(4)]))


def mutation_check():
    """A baseline run against the reading, then each mutant must be caught."""
    game = Game()
    cases = list(gen(1000, 3))
    got = [game.answer(case) for case in cases]
    wrong = [(c, g, model(c, game.etype)) for c, g in zip(cases, got) if g != model(c, game.etype)]
    need(not wrong, f"game.exe differs from the reading: {wrong[:3]}")
    print(f"ok: {len(cases)} Dragon Claw dos (row EType {game.etype})")
    for mutant in MUTANTS:
        caught = sum(g != model(c, game.etype, mutant) for g, c in zip(got, cases))
        need(caught, f"mutant {mutant} was not caught")
        print(f"caught: {mutant}: {caught} cases")


def main():
    """Run the command line's verb (the module docstring lists them)."""
    if sys.argv[1:] != ["--mutation-check"]:
        sys.exit(__doc__)
    mutation_check()


if __name__ == "__main__":
    main()
