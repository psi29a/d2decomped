# SPDX-License-Identifier: GPL-3.0-or-later
"""Release 37's path callback (FUN_005d40f0), by game.exe's own code.

    export D2_MPQ_DIR=/path/to/d2 D2_PATCH_INSTALLER=/path/to/LODPatch_114d.exe
    uv run python ring_range.py --mutation-check
    uv run python ring_range.py inc 40 1 > ../../tests/ring_range_cases.inc

Hooked, with their arguments checked: the missile's total frames FUN_0064a300,
the two writes FUN_0064a2b0 / FUN_0064a330, FUN_00650e40 (the missile's seed)
and the path's FUN_00648cf0, FUN_00648e70 and FUN_00649970.

Checked: no missile does nothing; total frames over 77 are written back as 77,
both times; the path takes type 10, then the capped frames. Not covered: what
the hooked calls compute, the frames FUN_0056ede0 gave the missile.

A case line is `missile total`; an answer is the calls in order.
"""
# gaps-runs: 0x5d40f0
import random
import sys

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

import drlg

CALLBACK, CAP = 0x5D40F0, 77
MUTANTS = ("cap_76", "uncapped_path", "no_path_type", "runs_without_missile")


def need(cond, what):
    """Stop the run on something the reading doesn't expect."""
    if not cond:
        raise SystemExit(f"ring_range: {what}")


class Game:
    """game.exe with a missile, a path and the hooks."""

    def __init__(self):
        """Plant the hooks."""
        e = self.e = drlg.boot()
        self.missile, self.path, self.spawn = e.alloc(0x100), e.alloc(0x100), e.alloc(0x40)
        e.w32(self.missile + 0x2C, self.path)
        self.calls, self.total = [], 0

        def regs(e):
            """The call's ECX and EDX."""
            return e.mu.reg_read(UC_X86_REG_ECX), e.mu.reg_read(UC_X86_REG_EDX)

        def total(e):
            """FUN_0064a300."""
            need(e.arg(0) == self.missile, "total args")
            return self.total

        def write(name):
            """FUN_0064a2b0 / FUN_0064a330."""
            def run(e):
                """The value, noted."""
                need(e.arg(0) == self.missile, f"{name} missile")
                self.calls.append(f"{name}:{e.arg(1)}")
                return 0
            return run

        def seed(e):
            """FUN_00650e40."""
            need(regs(e) == (self.missile + 0x20, self.spawn), "seed args")
            return 0

        def kind(e):
            """FUN_00648cf0."""
            need(e.arg(0) == self.path, "type path")
            self.calls.append(f"type:{e.arg(1)}")
            return 0

        def length(e):
            """FUN_00648e70."""
            need(e.arg(0) == self.path, "length path")
            self.calls.append(f"length:{e.arg(1)}")
            return 0

        def route(e):
            """FUN_00649970."""
            need((e.arg(0), e.arg(1), e.arg(2)) == (self.path, self.missile, 0), "route args")
            self.calls.append("route")
            return 0

        e.hook(0x64A300, total, 1)
        e.hook(0x64A2B0, write("total"), 2)
        e.hook(0x64A330, write("range"), 2)
        e.hook(0x650E40, seed, 0)
        e.hook(0x648CF0, kind, 2)
        e.hook(0x648E70, length, 2)
        e.hook(0x649970, route, 3)

    def answer(self, line):
        """One FUN_005d40f0 on a case line."""
        missile, total = map(int, line.split())
        self.calls, self.total = [], total
        self.e.call(CALLBACK, ecx=self.missile if missile else 0, edx=self.spawn)
        return " ".join(self.calls)


def model(line, mutant=None):
    """The reading: cap the total frames at 77, then the path."""
    missile, total = map(int, line.split())
    if not missile and mutant != "runs_without_missile":
        return ""
    cap = 76 if mutant == "cap_76" else CAP
    frames = min(total, cap)
    calls = [f"total:{cap}", f"range:{cap}"] if total > cap else []
    calls += [] if mutant == "no_path_type" else ["type:10"]
    calls += [f"length:{total if mutant == 'uncapped_path' else frames}", "route"]
    return " ".join(calls)


def gen(count, seed):
    """Frames around the cap and far over it, now and then no missile."""
    rng = random.Random(seed)
    for _ in range(count):
        total = rng.choice((1, 25, 76, 77, 78, rng.randrange(1, 400)))
        yield f"{int(rng.random() < 0.9)} {total}"


def inc(count, seed):
    """The C++ test's frozen answers: total frames and the frames game.exe leaves."""
    game = Game()
    print(f"// game.exe's FUN_005d40f0 (tools/emu/ring_range.py inc {count} {seed}): {{ total frames, frames left }}.")
    print("constexpr RangeCase kRangeCases[] = {")
    for total in sorted({int(line.split()[1]) for line in gen(count, seed)}):
        calls = dict(call.split(":") for call in game.answer(f"1 {total}").split() if ":" in call)
        print(f"    {{ {total}, {calls['length']} }},")
    print("};")


def mutation_check():
    """A baseline run against the reading, then each mutant must be caught."""
    game = Game()
    cases = list(gen(1000, 3))
    got = [game.answer(case) for case in cases]
    wrong = [(c, g, model(c)) for c, g in zip(cases, got) if g != model(c)]
    need(not wrong, f"game.exe differs from the reading: {wrong[:3]}")
    print(f"ok: {len(cases)} ring path callbacks")
    for mutant in MUTANTS:
        caught = sum(g != model(c, mutant) for g, c in zip(got, cases))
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
