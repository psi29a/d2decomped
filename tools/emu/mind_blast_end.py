# SPDX-License-Identifier: GPL-3.0-or-later
"""The end of Mind Blast's conversion (FUN_005d7310) and of Conversion's (FUN_005d01a0), by game.exe's own code.

    export D2_MPQ_DIR=/path/to/d2 D2_PATCH_INSTALLER=/path/to/LODPatch_114d.exe
    uv run python mind_blast_end.py --mutation-check
    uv run python mind_blast_end.py inc 60 1 > ../../tests/mind_blast_end_cases.inc

The callback FUN_005d7430 files on state 0x35. The multiply-divide FUN_00483360
runs for real. Hooked, with their arguments checked: the AI reset FUN_005543b0,
the state off FUN_00639db0, FUN_00554010, FUN_005b1a90, the lists
FUN_006256b0 / FUN_00625760, their stats FUN_00625d00, the unit's max life
FUN_00625d10 and stat FUN_00625480, the writes FUN_00627260, and the list's
removal FUN_006277e0 / FUN_00626cd0.

Checked: the product in 32 bits (bugs.md 61); the state comes off; with list 0x6d, the level back (stat 0xc from
0xb0), life in proportion to the old max (stat 0xb1) over the converted one,
at least 1 and **no more than the converted max**, then the old max; that list
and every list with flag 8 removed. Not covered: what the hooked calls do.

Conversion's end (FUN_005d01a0) runs on the same cases and hooks: the same calls but no floor at 1, no clamp
to the converted max, the old max written to stat 7 as stored, with no `<< 8`, and with no list 0x6d the flag 8
lists stay.

A case line is `level old cur life listed flagged`: the stored level and max,
the converted max and life (whole points), list 0x6d there or not, and lists
with flag 8. An answer is the calls in order.
"""
# gaps-runs: 0x483360 0x5d01a0 0x5d7310
import random
import sys

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

import drlg

END = 0x5D7310
CONVERSION_END = 0x5D01A0
MUTANTS = ("no_clamp", "no_floor", "old_max_kept_off", "lists_stay", "stats_without_list", "wide_product")
CONVERSION_MUTANTS = ("floor_at_one", "max_shifted", "lists_stay", "stats_without_list", "wide_product")


def need(cond, what):
    """Stop the run on something the reading doesn't expect."""
    if not cond:
        raise SystemExit(f"mind_blast_end: {what}")


class Game:
    """game.exe with a unit and the hooks."""

    def __init__(self):
        """Plant the hooks."""
        e = self.e = drlg.boot()
        self.unit, self.list, self.flag_list = (e.alloc(0x100) for _ in range(3))
        self.now = {}

        def regs(e):
            """The call's ECX and EDX."""
            return e.mu.reg_read(UC_X86_REG_ECX), e.mu.reg_read(UC_X86_REG_EDX)

        def note(text):
            """One call, kept."""
            self.now["calls"].append(text)

        def quiet(e):
            """FUN_005543b0, FUN_00554010, FUN_005b1a90."""
            return 0

        def off(e):
            """FUN_00639db0."""
            need((e.arg(0), e.arg(1), e.arg(2)) == (self.unit, 0x35, 0), "state args")
            note("off")
            return 0

        def find(e):
            """FUN_006256b0."""
            need((e.arg(0), e.arg(1)) == (self.unit, 0x6D), "list args")
            return self.list if self.now["listed"] else 0

        def stored(e):
            """FUN_00625d00."""
            need((e.arg(0), e.arg(2)) == (self.list, 0), "stored args")
            return self.now[{0xB0: "level", 0xB1: "old"}[e.arg(1)]]

        def max_life(e):
            """FUN_00625d10."""
            need(e.arg(0) == self.unit, "max unit")
            return self.now["cur"] << 8

        def life(e):
            """FUN_00625480."""
            need((e.arg(0), e.arg(1), e.arg(2)) == (self.unit, 6, 0), "life args")
            return self.now["life"] << 8

        def write(e):
            """FUN_00627260."""
            need((e.arg(0), e.arg(3)) == (self.unit, 0), "write args")
            note(f"stat:{e.arg(1)}={e.arg(2)}")
            return 0

        def detach(e):
            """FUN_006277e0."""
            need(e.arg(0) == self.unit, "detach unit")
            note("detach:" + ("6d" if e.arg(1) == self.list else "8"))
            return 0

        def free(e):
            """FUN_00626cd0."""
            return 0

        def flagged(e):
            """FUN_00625760."""
            need((e.arg(0), e.arg(1)) == (self.unit, 8), "flag args")
            self.now["flagged"] -= 1
            return self.flag_list if self.now["flagged"] >= 0 else 0

        e.hook(0x5543B0, quiet, 1)
        e.hook(0x639DB0, off, 3)
        e.hook(0x554010, quiet, 0)
        e.hook(0x5B1A90, quiet, 0)
        e.hook(0x6256B0, find, 2)
        e.hook(0x625D00, stored, 3)
        e.hook(0x625D10, max_life, 1)
        e.hook(0x625480, life, 3)
        e.hook(0x627260, write, 4)
        e.hook(0x6277E0, detach, 2)
        e.hook(0x626CD0, free, 1)
        e.hook(0x625760, flagged, 2)

    def answer(self, line, end=END):
        """One end callback (FUN_005d7310, or FUN_005d01a0) on a case line."""
        level, old, cur, life, listed, flagged = map(int, line.split())
        self.now = {"level": level, "old": old, "cur": cur, "life": life, "listed": listed, "flagged": flagged, "calls": []}
        self.e.call(end, 0, ecx=self.unit, edx=0x35)
        return " ".join(self.now["calls"])


def mul_div(value, times, over):
    """FUN_00483360 for value <= 0x100000: a 32-bit product when times <= 0x10000 (bugs.md 61)."""
    if times > 0x10000:
        return (times // over) * value if over <= times >> 4 else value * times // over
    product = (value * times) & 0xFFFFFFFF
    signed = product - (1 << 32) if product >= 1 << 31 else product
    quotient = abs(signed) // over
    return -quotient if signed < 0 else quotient


def model(line, mutant=None):
    """The reading: off, the three stats off list 0x6d, then the flag 8 lists."""
    level, old, cur, life, listed, flagged = map(int, line.split())
    calls = ["off"]
    if listed or mutant == "stats_without_list":
        new = life * old // cur if mutant == "wide_product" else mul_div(old, life, cur)
        if mutant != "no_floor":
            new = max(new, 1)
        if mutant != "no_clamp":
            new = min(new, cur)
        max_life = cur if mutant == "old_max_kept_off" else old
        calls += [f"stat:12={level}", f"stat:6={new << 8}", f"stat:7={max_life << 8}", "detach:6d"]
    if mutant != "lists_stay":
        calls += ["detach:8"] * flagged
    return " ".join(calls)


def conversion_model(line, mutant=None):
    """The reading of FUN_005d01a0: as Mind Blast's, with no floor, no clamp and the old max as stored."""
    level, old, cur, life, listed, flagged = map(int, line.split())
    calls = ["off"]
    if listed or mutant == "stats_without_list":
        new = life * old // cur if mutant == "wide_product" else mul_div(old, life, cur)
        if mutant == "floor_at_one":
            new = max(new, 1)
        max_life = old << 8 if mutant == "max_shifted" else old
        calls += [f"stat:12={level}", f"stat:6={(new << 8) & 0xFFFFFFFF}", f"stat:7={max_life}", "detach:6d"]
        if mutant != "lists_stay":                                # only with list 0x6d, unlike Mind Blast's end
            calls += ["detach:8"] * flagged
    return " ".join(calls)


def gen(count, seed):
    """Converted maxima below the old, life from 1 to full, now and then no list."""
    rng = random.Random(seed)
    for _ in range(count):
        old = rng.choice((1, 7, 120, 5000, rng.randrange(1, 200000)))
        cur = max(old * rng.randrange(1, 101) // 100, 1)
        life = rng.choice((0, 1, cur, max(cur - 1, 0), rng.randrange(cur + 1)))
        yield f"{rng.choice((2, 36, 85))} {old} {cur} {life} {int(rng.random() < 0.9)} {rng.randrange(3)}"


def inc(count, seed):
    """The C++ test's frozen answers: the converted unit, then its level, max and life restored."""
    game = Game()
    print(f"// game.exe's FUN_005d7310 (tools/emu/mind_blast_end.py inc {count} {seed}):")
    print("// { old level, old max, converted max, converted life, the level, max and life it ends with }")
    print("constexpr EndCase kEndCases[] = {")
    for line in gen(count, seed):
        level, old, cur, life = map(int, line.split()[:4])
        stats = dict(word[5:].split("=") for word in game.answer(f"{level} {old} {cur} {life} 1 0").split() if word.startswith("stat:"))
        print(f"    {{ {level}, {old}, {cur}, {life}, {stats['12']}, {int(stats['7']) >> 8}, {int(stats['6']) >> 8} }},")
    print("};")
    print("// Conversion's end (FUN_005d01a0) on the same cases: its max is stat 7 as written, its life stat 6 >> 8.")
    print("constexpr EndCase kConversionEnds[] = {")
    for line in gen(count, seed):
        level, old, cur, life = map(int, line.split()[:4])
        answer = game.answer(f"{level} {old} {cur} {life} 1 0", CONVERSION_END)
        stats = dict(word[5:].split("=") for word in answer.split() if word.startswith("stat:"))
        value = int(stats["6"])
        value -= (1 << 32) if value >= 1 << 31 else 0
        print(f"    {{ {level}, {old}, {cur}, {life}, {stats['12']}, {stats['7']}, {value >> 8} }},")
    print("};")


def mutation_check():
    """A baseline run against the reading, then each mutant must be caught."""
    game = Game()
    cases = list(gen(1000, 3))
    got = [game.answer(case) for case in cases]
    wrong = [(c, g, model(c)) for c, g in zip(cases, got, strict=True) if g != model(c)]
    need(not wrong, f"game.exe differs from the reading: {wrong[:3]}")
    print(f"ok: {len(cases)} Mind Blast conversion ends")
    for mutant in MUTANTS:
        caught = sum(g != model(c, mutant) for g, c in zip(got, cases, strict=True))
        need(caught, f"mutant {mutant} was not caught")
        print(f"caught: {mutant}: {caught} cases")
    got = [game.answer(case, CONVERSION_END) for case in cases]
    wrong = [(c, g, conversion_model(c)) for c, g in zip(cases, got, strict=True) if g != conversion_model(c)]
    need(not wrong, f"game.exe differs from the reading of FUN_005d01a0: {wrong[:3]}")
    print(f"ok: {len(cases)} Conversion ends")
    for mutant in CONVERSION_MUTANTS:
        caught = sum(g != conversion_model(c, mutant) for g, c in zip(got, cases, strict=True))
        need(caught, f"mutant {mutant} was not caught")
        print(f"caught: Conversion {mutant}: {caught} cases")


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
