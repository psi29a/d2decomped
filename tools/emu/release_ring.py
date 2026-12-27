# SPDX-License-Identifier: GPL-3.0-or-later
"""The releases that start at the target (FUN_005d4e70, FUN_005d4f40, FUN_005d5010), by game.exe's own code.

    export D2_MPQ_DIR=/path/to/d2 D2_PATCH_INSTALLER=/path/to/LODPatch_114d.exe
    uv run python release_ring.py --mutation-check

srvdofunc 37 (FUN_005d4e70), 143 (FUN_005d4f40) and 40 (FUN_005d5010) on the
six charge-up rows of 1.14d's tables. FUN_005d3cf0 (the count's missile) and
FUN_005d3da0 (the count's prgcalc) run for real. Hooked, with their arguments
checked: the target's spot FUN_0056d2c0, the state's list and count
(FUN_006256b0, FUN_00625d00), the calc FUN_00646ca0 (the case's value for the
field asked), and what each launches (FUN_005d4150, FUN_005d4870, FUN_0056ede0).

Checked: the unit's seed steps once in 37 and 143 before anything else (a
missing target or missile included) and not in 40; the missile and, for 37 and
143, the ring's step. Not covered: the ring loops and path callbacks
themselves, and what FUN_0056ede0 makes.

A case line is `func skill lvl count target calc1 calc2 calc3 aurarange`; an
answer is `draws missile step` (missile 0 none, step -1 for 40).
"""
# gaps-runs: 0x5d4e70 0x5d4f40 0x5d5010
import random
import sys

import drlg

FUNCS = {37: 0x5D4E70, 143: 0x5D4F40, 40: 0x5D5010}
SEED = (0x12345678, 0x29A)
MULTIPLIER = 0x6AC690C5
MUTANTS = ("no_step", "step_after_checks", "forty_steps", "first_missile")


def need(cond, what):
    """Stop the run on something the reading doesn't expect."""
    if not cond:
        raise SystemExit(f"release_ring: {what}")


def signed(value):
    """A 16-bit field as the game reads it."""
    return value - 0x10000 if value >= 0x8000 else value


class Game:
    """game.exe with its tables loaded, a unit, and the hooks."""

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
                self.rows[skill] = {"state": state, "stat": signed(e.r16(row + 0x54)),
                                    "missiles": [signed(e.r16(row + 0x48 + 2 * k)) for k in range(3)],
                                    "calcs": [e.r32(row + 0x38 + 4 * k) for k in range(3)], "range": e.r32(row + 0x64)}
        need(len(self.rows) == 6, f"six charge-up rows: {sorted(self.rows)}")
        self.game, self.unit, self.record = (e.alloc(0x200) for _ in range(3))
        self.now = {}

        def spot(e):
            """FUN_0056d2c0: the target's spot."""
            if not self.now["target"]:
                return 0
            e.w32(e.arg(0), 700)
            e.w32(e.arg(1), 900)
            return 1

        def list_of(e):
            """FUN_006256b0: the state's list."""
            need(e.arg(0) == self.unit and e.arg(1) == self.rows[self.now["skill"]]["state"], "list args")
            return 0x10000 if self.now["count"] else 0

        def stat(e):
            """FUN_00625d00: the charges held."""
            need((e.arg(0), e.arg(1), e.arg(2)) == (0x10000, self.rows[self.now["skill"]]["stat"], 0), "stat args")
            return self.now["count"]

        def calc(e):
            """FUN_00646ca0: the case's value for the field asked (the rows' empty fields share -1)."""
            need((e.arg(0), e.arg(2), e.arg(3)) == (self.unit, self.now["skill"], self.now["lvl"]), "calc args")
            row = self.rows[self.now["skill"]]
            fields = self.now["asked"]
            fields.append(e.arg(1))
            names = [k for k, at in enumerate(row["calcs"]) if at == e.arg(1)]
            if e.arg(1) == 0xFFFFFFFF:
                return 0
            if names:
                return self.now["calcs"][names[0]]
            need(e.arg(1) == row["range"], f"calc offset {e.arg(1):x}")
            return self.now["calcs"][3]

        e.hook(0x56D2C0, spot, 2)
        e.hook(0x6256B0, list_of, 2)
        e.hook(0x625D00, stat, 3)
        e.hook(0x646CA0, calc, 4)
        e.hook(0x5D4150, lambda e: self.ring(e, 37), 8)
        e.hook(0x5D4870, lambda e: self.ring(e, 143), 8)
        e.hook(0x56EDE0, self.standing, 5)

    def ring(self, e, func):
        """FUN_005d4150 / FUN_005d4870: the missile and step."""
        from unicorn.x86_const import UC_X86_REG_ECX
        need(self.now["func"] == func, "ring callee")
        args = [e.arg(k) for k in range(8)]
        need(self.now["skill"] in args and self.now["lvl"] in args, f"ring args {args}")
        missile = e.mu.reg_read(UC_X86_REG_ECX) if func == 143 else args[2]
        self.now["out"] = (missile, args[7])
        return 0

    def standing(self, e):
        """FUN_0056ede0: the missile standing at the spot."""
        need(self.now["func"] == 40, "standing callee")
        need((e.arg(0), e.arg(1), e.arg(3), e.arg(4)) == (self.now["skill"], self.now["lvl"], 700, 900), "standing args")
        self.now["out"] = (e.arg(2), -1)
        return 0

    def answer(self, line):
        """One release on a case line."""
        func, skill, lvl, count, target, *calcs = map(int, line.split())
        e = self.e
        self.now = {"func": func, "skill": skill, "lvl": lvl, "count": count, "target": target, "calcs": calcs, "out": (0, -1), "asked": []}
        e.w32(self.unit + 0x20, SEED[0])
        e.w32(self.unit + 0x24, SEED[1])
        e.call(FUNCS[func], skill, lvl, ecx=self.game, edx=self.unit)
        low, high, draws = SEED[0], SEED[1], 0
        while (low, high) != (e.r32(self.unit + 0x20), e.r32(self.unit + 0x24)):
            product = low * MULTIPLIER + high
            low, high, draws = product & 0xFFFFFFFF, product >> 32, draws + 1
            need(draws <= 4, "seed")
        return f"{draws} {self.now['out'][0]} {self.now['out'][1]}"


def model(line, rows, mutant=None):
    """The reading: the step first, then the count's missile and the count's prgcalc or aurarange."""
    func, skill, lvl, count, target, calc1, calc2, calc3, aurarange = map(int, line.split())
    row = rows[skill]
    held = min(max(count, 1), 3)
    missile = row["missiles"][0 if mutant == "first_missile" else held - 1]
    fired = target and missile > 0 and lvl > 0 if func == 40 else target and missile > 0
    draws = int(func != 40)
    if mutant == "no_step":
        draws = 0
    elif mutant == "forty_steps":
        draws = 1
    elif mutant == "step_after_checks":
        draws = int(func != 40 and fired)
    if not fired:
        return f"{draws} 0 -1"
    if func == 40:
        return f"{draws} {missile} -1"
    values = [calc1, calc2, calc3]
    step = values[held - 1] if row["calcs"][held - 1] != 0xFFFFFFFF else 0
    if not step:
        step = aurarange if row["range"] != 0xFFFFFFFF else 0
    return f"{draws} {missile} {step}"


def gen(rows, count, seed):
    """Every func and row, counts past both ends, no target, empty calcs."""
    rng = random.Random(seed)
    for _ in range(count):
        func = rng.choice((37, 143, 40))
        lvl = rng.choice((1, 20, 25)) if func != 40 else rng.choice((0, 1, 20, 25))
        yield " ".join(map(str, [func, rng.choice(sorted(rows)), lvl, rng.randrange(1, 4), int(rng.random() < 0.8)]
                           + [rng.choice((0, 2, 4, 16)) for _ in range(4)]))


def mutation_check():
    """A baseline run against the reading, then each mutant must be caught."""
    game = Game()
    cases = list(gen(game.rows, 2000, 3))
    got = [game.answer(case) for case in cases]
    wrong = [(c, g, model(c, game.rows)) for c, g in zip(cases, got) if g != model(c, game.rows)]
    need(not wrong, f"game.exe differs from the reading: {wrong[:3]}")
    print(f"ok: {len(cases)} releases at a target")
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
