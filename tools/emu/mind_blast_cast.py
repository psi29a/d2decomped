# SPDX-License-Identifier: GPL-3.0-or-later
"""A Mind Blast cast (FUN_005d76e0 -> FUN_005d7680 -> FUN_005d7430 -> FUN_005d72b0), by game.exe's own code.

    export D2_MPQ_DIR=/path/to/d2 D2_PATCH_INSTALLER=/path/to/LODPatch_114d.exe
    uv run python mind_blast_cast.py --mutation-check
    uv run python mind_blast_cast.py inc > ../../tests/mind_blast_cast_cases.inc

Skills.txt row 273 of 1.14d's tables. FUN_005d3da0, FUN_00645c10 (the chance),
the record's rolls FUN_0056e170 and FUN_0056e0c0 and the seed code run for
real; the walk FUN_0056b7e0 is stood in for by calling its callback
FUN_005d7680 on each of the case's units, in order.

Hooked: the spot (FUN_0056d2c0), the calc (FUN_00646ca0), the skill's physical,
element and length (FUN_00647bc0, FUN_00647d00, FUN_00644d50, FUN_00644e40,
FUN_00644f20), each unit's tests (FUN_0063ee90 a hireling, FUN_006259b0 not
evil, FUN_0056e2f0 swaps its AI), the state list and unit calls of a
conversion, and the blow (FUN_0057c6c0, FUN_0057cee0: the record noted).

Not covered: the walk's own filter and order, the level and life a converted
unit comes down to (d2d's turn_good), how the blow resolves.

A case line is `level radius phys_lo phys_hi seed held units`, the physical in
points, `held` whether state 0x35 is already on each unit and `units` a letter
each: e eligible, h a hireling, g good, n no AI swap. An answer is `seed_low
seed_high radius chance` and then for each unit `T:frames` (converted, its
state's frames) or `B:physical:flags` (struck: the record's 256ths and result
flags).
"""
# gaps-runs: 0x5d76e0 0x5d7680 0x5d7430 0x5d72b0
import random
import sys

from unicorn.x86_const import UC_X86_REG_ECX

import drlg

DO, CALLBACK, BLAST = 0x5D76E0, 0x5D7680, 273
M32 = 0xFFFFFFFF
MULTIPLIER = 0x6AC690C5
FRAME = 1000
MUTANTS = ("rolled_per_unit", "chance_strict", "held_skips_the_draw", "duration_without_base", "no_knockback",
           "inclusive_maximum")


def need(cond, what):
    """Stop the run on something the reading doesn't expect."""
    if not cond:
        raise SystemExit(f"mind_blast_cast: {what}")


def roll(seed, span):
    """FUN_0045c390: a draw under `span`, none when it isn't positive."""
    if span <= 0:
        return seed, 0
    product = seed[0] * MULTIPLIER + seed[1]
    seed = (product & M32, product >> 32)
    return seed, (seed[0] & (span - 1) if span & (span - 1) == 0 else seed[0] % span)


class Game:
    """game.exe with its tables loaded, a caster, the units and the hooks."""

    def __init__(self):
        """Read the row and plant the hooks."""
        e = self.e = drlg.boot()
        tables = e.r32(0x744304)
        row = e.r32(tables + 0xB98) + BLAST * 0x23C
        self.par = [e.r32(row + 0x148 + 4 * k) for k in range(8)]
        self.prg, self.range = e.r32(row + 0x38), e.r32(row + 0x64)
        self.result_flags = e.r16(row + 0x12E)
        self.game, self.caster, self.ctx, self.record, self.walk = (e.alloc(0x200) for _ in range(5))
        self.units = [e.alloc(0x200) for _ in range(8)]
        self.now = {}
        self._hooks()

    def _hooks(self):
        """Plant the stand-ins the module docstring lists."""
        e = self.e

        def spot(e):
            """FUN_0056d2c0: the point cast at."""
            e.w32(e.arg(0), 700)
            e.w32(e.arg(1), 900)
            return 1

        def calc(e):
            """FUN_00646ca0: aurarange; the empty prgcalc1 is 0."""
            need((e.arg(0), e.arg(2), e.arg(3)) == (self.caster, BLAST, self.now["level"]), "calc args")
            if e.arg(1) == M32:
                return 0
            need(e.arg(1) == self.range, f"calc offset {e.arg(1):x}")
            return self.now["radius"]

        def walk(e):
            """FUN_0056b7e0: keep the callback's argument and the record."""
            need((e.arg(0), e.arg(1), e.arg(4)) == (700, 900, CALLBACK), "walk args")
            self.now["walk"] = e.arg(2)
            args = e.arg(5)
            e.mu.mem_write(self.record, e.read(e.r32(args), 0x70))
            e.w32(self.walk, self.record)
            for k in (1, 2, 3):
                e.w32(self.walk + 4 * k, e.r32(args + 4 * k))
            self.now["chance"] = e.r32(args + 4)
            return 0

        def kind(unit):
            """The case's letter for a unit."""
            return self.now["units"][self.units.index(unit)]

        def state_list(e):
            """FUN_006256b0: 0x35's list when held."""
            return 0x30000 if e.arg(1) == 0x35 and self.now["held"] else 0

        def end(e):
            """FUN_006260b0: the state's end frame."""
            self.now["end"] = e.arg(1)
            return 0

        def struck(e):
            """FUN_0057cee0: the record as it lands."""
            record = e.arg(1)
            self.now["out"] = f"B:{e.r32(record + 8)}:{e.r16(record + 4)}"
            return 0

        e.hook(0x56D2C0, spot, 2)
        e.hook(0x646CA0, calc, 4)
        e.hook(0x56B7E0, walk, 9)
        e.hook(0x647BC0, lambda e: self.now["lo"] * 256, 4)
        e.hook(0x647D00, lambda e: self.now["hi"] * 256, 4)
        e.hook(0x644D50, lambda e: 0, 4)
        e.hook(0x644E40, lambda e: 0, 4)
        e.hook(0x644F20, lambda e: 0, 4)
        e.hook(0x63EE90, lambda e: int(kind(e.arg(0)) == "h"), 1)
        e.hook(0x6259B0, lambda e: int(kind(e.arg(0)) == "g"), 1)
        e.hook(0x56E2F0, lambda e: int(kind(e.mu.reg_read(UC_X86_REG_ECX)) != "n"), 0)
        e.hook(0x6256B0, state_list, 2)
        e.hook(0x6251F0, lambda e: 0x30000, 5)
        e.hook(0x6260B0, end, 2)
        e.hook(0x625480, lambda e: 1 if e.arg(0) in self.units else 99, 3)
        e.hook(0x625760, lambda e: 0, 2)
        for address, args in ((0x6252D0, 2), (0x625CE0, 2), (0x626E10, 3), (0x639DB0, 3), (0x5417D0, 4), (0x56E580, 0),
                              (0x5543B0, 1), (0x5B1900, 2), (0x620C10, 2), (0x57C6C0, 2)):
            e.hook(address, lambda e: 0, args)
        e.hook(0x57CEE0, struck, 2)

    def answer(self, line):
        """One cast on a case line."""
        level, radius, lo, hi, seed, held, units = line.split()
        level, radius, lo, hi, seed, held = map(int, (level, radius, lo, hi, seed, held))
        e = self.e
        self.now = {"level": level, "radius": radius, "lo": lo, "hi": hi, "held": held, "units": units}
        e.w32(self.game + 0xA8, FRAME)
        e.w32(self.caster + 0x20, seed)
        e.w32(self.caster + 0x24, 0x29A)
        e.call(DO, BLAST, level, ecx=self.game, edx=self.caster)
        out = []
        for k in range(len(units)):
            unit = self.units[k]
            e.mu.mem_write(unit, bytes(0x200))
            e.w32(unit, 1)
            for at, value in ((0, self.game), (4, self.caster), (8, 0), (12, self.walk)):
                e.w32(self.ctx + at, value)
            self.now["out"] = None
            e.call(CALLBACK, ecx=self.ctx, edx=unit)
            out.append(self.now["out"] or f"T:{self.now['end'] - FRAME}")
        return " ".join([str(e.r32(self.caster + 0x20)), str(e.r32(self.caster + 0x24)), str(self.now["walk"]),
                         str(self.now["chance"]), *out])


def model(line, par, flags, mutant=None):
    """The reading: one physical roll, then per unit the chance, and the duration for those it takes."""
    level, radius, lo, hi, seed, held, units = line.split()
    level, radius, lo, hi, seed, held = map(int, (level, radius, lo, hi, seed, held))
    state = (seed, 0x29A)
    span = (hi - lo) * 256 + (1 if mutant == "inclusive_maximum" else 0)
    # dm(Param5, Param6), FUN_00645b20: the usual diminishing form.
    chance = par[4] + (par[5] - par[4]) * (110 * level // (level + 6)) // 100
    state, first = roll(state, span)
    out = []
    for unit in units:
        converted = False
        if unit == "e":
            state, draw = roll(state, 100)
            converted = draw < chance if mutant == "chance_strict" else draw <= chance
        if converted:
            frames = 0
            if not (held and mutant == "held_skips_the_draw"):
                state, frames = roll(state, par[3])
            out.append(f"T:{frames + (0 if mutant == 'duration_without_base' else par[2])}")
        else:
            if mutant == "rolled_per_unit" and out:
                state, first = roll(state, span)
            out.append(f"B:{lo * 256 + first}:{flags & ~8 if mutant == 'no_knockback' else flags}")
    return " ".join([str(state[0]), str(state[1]), str(radius), str(chance), *out])


def gen(count, seed):
    """Levels, physical ranges empty and not, every kind of unit, a state already on."""
    rng = random.Random(seed)
    for _ in range(count):
        lo = rng.choice((1, 10, 40))
        units = "".join(rng.choice("eeeeehgn") for _ in range(rng.randrange(1, 6)))
        yield " ".join(map(str, [rng.choice((1, 2, 5, 12, 20, 40)), rng.choice((2, 4, 7)), lo, lo + rng.choice((0, 1, 10, 64)),
                                 rng.getrandbits(32), int(rng.random() < 0.2), units]))


def inc():
    """The C++ test's frozen answers."""
    game = Game()
    print("// Stock game.exe 1.14d's Mind Blast casts (tools/emu/mind_blast_cast.py inc): a case line and its")
    print("// answer (the module docstring gives both).")
    print(f"constexpr int kPar3 = {game.par[2]}, kPar4 = {game.par[3]}, kPar5 = {game.par[4]}, kPar6 = {game.par[5]};")
    print(f"constexpr int kResultFlags = {game.result_flags};")
    print("constexpr BlastCase kBlastCases[] = {")
    for line in gen(200, 5):
        if not set(line.split()[-1]) - set("en"):
            print(f'    {{ "{line}",\n      "{game.answer(line)}" }},')
    print("};")


def mutation_check():
    """A baseline run against the reading, then each mutant must be caught."""
    game = Game()
    cases = list(gen(2000, 3))
    got = [game.answer(case) for case in cases]
    wrong = [(c, g, model(c, game.par, game.result_flags)) for c, g in zip(cases, got) if g != model(c, game.par, game.result_flags)]
    need(not wrong, f"{len(wrong)} differ from the reading: {wrong[:3]}")
    print(f"ok: {len(cases)} Mind Blast casts")
    for mutant in MUTANTS:
        caught = sum(g != model(c, game.par, game.result_flags, mutant) for g, c in zip(got, cases))
        need(caught, f"mutant {mutant} was not caught")
        print(f"caught: {mutant}: {caught} cases")


def main():
    """Run the command line's verb (the module docstring lists them)."""
    if sys.argv[1:] == ["--mutation-check"]:
        mutation_check()
    elif sys.argv[1:] == ["inc"]:
        inc()
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()
