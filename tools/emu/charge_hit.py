# SPDX-License-Identifier: GPL-3.0-or-later
"""A charge-up's do (FUN_005d3490, do 34; FUN_005d35d0, do 35), by game.exe's own code.

    export D2_MPQ_DIR=/path/to/d2 D2_PATCH_INSTALLER=/path/to/LODPatch_114d.exe
    uv run python charge_hit.py --mutation-check

The six charge-up rows of 1.14d's tables. Hooked, with their arguments
checked: the target FUN_00553540, the skill's to-hit FUN_006449f0, the hit
record's build FUN_0057ec10, its store and read (FUN_0057dbf0, FUN_0057d690),
the charge FUN_005d3320, the blow FUN_0057d4f0, and do 35's two hand items
(FUN_0063bde0, FUN_0062a4e0, FUN_00629bb0).

Checked: nothing without a target; the to-hit is the skill's alone (no stat
0x145); the record is stored with the row's SrcDam; the charge is added only
when the record's hit flag is set, before the blow resolves; do 35 is do 34
after setting or clearing unit flag +0xc4 0x40. Not covered: the hit roll,
the stored record's damage, the blow.

A case line is `skill lvl target hit mode inventory claws event`; an answer is
the calls in order, then the unit's flags.
"""
# gaps-runs: 0x5d3490 0x5d35d0
import random
import sys

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

import drlg

DO = {34: 0x5D3490, 35: 0x5D35D0}
MUTANTS = ("charge_on_miss", "charge_after_blow", "srcdam_zero", "no_target_charges", "flag_parity", "one_claw_dual")


def need(cond, what):
    """Stop the run on something the reading doesn't expect."""
    if not cond:
        raise SystemExit(f"charge_hit: {what}")


def signed(value):
    """A 16-bit field as the game reads it."""
    return value - 0x10000 if value >= 0x8000 else value


class Game:
    """game.exe with its tables loaded, a unit with an inventory, and the hooks."""

    def __init__(self):
        """Read the charge-up rows and plant the hooks."""
        e = self.e = drlg.boot()
        tables = e.r32(0x744304)
        rows, count = e.r32(tables + 0xB98), e.r32(tables + 0xBA0)
        self.rows = {}
        for skill in range(count):
            row = rows + skill * 0x23C
            state = signed(e.r16(row + 0x80))
            if 122 <= state <= 127 and e.r32(row + 4) & 4:
                self.rows[skill] = {"state": state, "stat": signed(e.r16(row + 0x54)), "srcdam": e.read(row + 0x1A5, 1)[0]}
        need(len(self.rows) == 6, f"six charge-up rows: {sorted(self.rows)}")
        self.game, self.unit, self.target, self.record, self.inventory = (e.alloc(0x200) for _ in range(5))
        self.now = {}

        def regs(e):
            """The call's ECX and EDX."""
            return e.mu.reg_read(UC_X86_REG_ECX), e.mu.reg_read(UC_X86_REG_EDX)

        def note(text):
            """One call, kept."""
            self.now["calls"].append(text)

        def target(e):
            """FUN_00553540: the swing's target."""
            need((e.arg(0), e.arg(1)) == (self.game, self.unit), "target args")
            return self.target if self.now["target"] else 0

        def tohit(e):
            """FUN_006449f0: the skill's to-hit."""
            need((e.arg(0), e.arg(1), e.arg(2)) == (self.unit, self.now["skill"], self.now["lvl"]), "to-hit args")
            return 77

        def build(e):
            """FUN_0057ec10: the roll, its answer the record's flags."""
            need(regs(e) == (self.game, self.unit) and (e.arg(0), e.arg(1), e.arg(2)) == (self.target, 77, 0), "build args")
            note("roll")
            return self.now["hit"]

        def store(e):
            """FUN_0057dbf0: the record kept, with its SrcDam byte."""
            need(regs(e) == (self.game, self.unit) and e.arg(0) == self.target, "store args")
            need(e.r16(e.arg(1) + 4) == self.now["hit"], "stored flags")
            note(f"store:{e.arg(2) & 0xFF}")
            return 0

        def read(e):
            """FUN_0057d690: the stored record."""
            need(regs(e) == (self.unit, self.target), "read args")
            e.w32(self.record + 4, self.now["hit"])
            return self.record

        def charge(e):
            """FUN_005d3320: the charge."""
            row = self.rows[self.now["skill"]]
            need((e.arg(0), e.arg(1), e.arg(2), e.arg(3), e.arg(4)) == (self.game, self.now["skill"], self.now["lvl"], row["state"], row["stat"]), "charge args")
            note("charge")
            return 1

        def blow(e):
            """FUN_0057d4f0: the stored blow resolved."""
            need(regs(e) == (self.game, self.unit) and (e.arg(0), e.arg(1)) == (self.target, 0), "blow args")
            note("blow")
            return 0

        def hand(e):
            """FUN_0063bde0: the item in body cell 4 or 5."""
            need(e.arg(0) == self.inventory and e.arg(1) in (4, 5), "hand args")
            return 0x30000 + e.arg(1) if self.now["claws"] == 2 or (self.now["claws"] == 1 and e.arg(1) == 4) else 0

        e.hook(0x553540, target, 2)
        e.hook(0x6449F0, tohit, 3)
        e.hook(0x57EC10, build, 3)
        e.hook(0x57DBF0, store, 3)
        e.hook(0x57D690, read, 0)
        e.hook(0x5D3320, charge, 5)
        e.hook(0x57D4F0, blow, 2)
        e.hook(0x63BDE0, hand, 2)
        e.hook(0x62A4E0, lambda e: 1, 1)
        e.hook(0x629BB0, lambda e: int(e.arg(1) == 0x2D), 2)

    def answer(self, line):
        """One do on a case line."""
        skill, lvl, target, hit, mode, inventory, claws, event = map(int, line.split())
        e = self.e
        self.now = {"skill": skill, "lvl": lvl, "target": target, "hit": hit, "claws": claws, "calls": []}
        e.w32(self.unit + 0x60, self.inventory if inventory else 0)
        e.w32(self.unit + 0x38, event << 8)
        e.w32(self.unit + 0xC4, 0x10)
        e.call(DO[mode], skill, lvl, ecx=self.game, edx=self.unit)
        return " ".join(self.now["calls"] + [f"flags:{e.r32(self.unit + 0xC4):x}"])


def model(line, rows, mutant=None):
    """The reading: do 35's flag, then do 34's roll, store, charge on a hit, blow."""
    skill, _lvl, target, hit, mode, inventory, claws, event = map(int, line.split())
    flags = 0x10
    if mode == 35:
        dual = claws == 2 or (claws == 1 and mutant == "one_claw_dual")
        odd = bool(event & 1) != (mutant == "flag_parity")
        flags |= 0 if (not inventory or dual) and not odd else 0x40
    calls = []
    if target or mutant == "no_target_charges":
        srcdam = 0 if mutant == "srcdam_zero" else rows[skill]["srcdam"] or 0x80
        calls = ["roll", f"store:{srcdam}"]
        charged = ["charge"] if hit & 1 or mutant == "charge_on_miss" else []
        calls += ["blow"] + charged if mutant == "charge_after_blow" else charged + ["blow"]
    return " ".join(calls + [f"flags:{flags:x}"])


def gen(rows, count, seed):
    """Every row, both dos: hit or miss, target or none, two claws, one or none."""
    rng = random.Random(seed)
    for _ in range(count):
        yield " ".join(map(str, [rng.choice(sorted(rows)), rng.choice((1, 20, 25)), int(rng.random() < 0.85), rng.randrange(2),
                                 rng.choice((34, 35)), rng.randrange(2), rng.randrange(3), rng.randrange(4)]))


def mutation_check():
    """A baseline run against the reading, then each mutant must be caught."""
    game = Game()
    cases = list(gen(game.rows, 2000, 3))
    got = [game.answer(case) for case in cases]
    wrong = [(c, g, model(c, game.rows)) for c, g in zip(cases, got) if g != model(c, game.rows)]
    need(not wrong, f"game.exe differs from the reading: {wrong[:3]}")
    print(f"ok: {len(cases)} charge-up dos")
    for mutant in MUTANTS:
        caught = sum(g != model(c, game.rows, mutant) for g, c in zip(got, cases))
        need(caught, f"mutant {mutant} was not caught")
        print(f"caught: {mutant}: {caught} cases")


def main():
    """Run the command line's verb (the module docstring lists them)."""
    if sys.argv[1:] != ["--mutation-check"]:
        sys.exit(__doc__)
    mutation_check()


if __name__ == "__main__":
    main()
