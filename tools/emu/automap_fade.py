# SPDX-License-Identifier: GPL-3.0-or-later
"""The Fade Automap option's values, by game.exe's own FUN_0045a4c0, FUN_004576f0 and FUN_004576c0.

    export D2_MPQ_DIR=/path/to/d2
    uv run python automap_fade.py --mutation-check
    uv run python automap_fade.py inc 60 1 > ../../tests/automap_fade_cases.inc   # test_automap_fade's fixture

Hooked: the registry read FUN_00414f10 and write FUN_004150e0 (AutoMapFade, 0x6d66a0, is recorded) and the cel
loader FUN_0045a2b0.

A case line is `seq ops`, ops split by `;`: `L<v>` a game's load with v saved, `S<0|1>` the mini map off / on,
`C<v>` a choice (FUN_004576f0), `H` the hotkey (0x468a70), `D` a cel draw (FUN_004576c0). An answer is `seq` then
`drawn,saved` after each op.
"""
# gaps-runs: FUN_0045a4c0 FUN_004576f0 FUN_004576c0
import random
import sys

import checked_emu

FADE_KEY = 0x6D66A0
MUTANTS = ("rewrite_saved", "chosen_from_load", "choice_keeps_centre", "rewrite_not_kept", "hotkey_skips_rewrite")


def need(cond, what):
    """Stop the run on something the reading doesn't expect."""
    if not cond:
        raise SystemExit(f"automap_fade: {what}")


def gen(count, seed):
    """Random runs of ops, a load first. A choice is never the value drawn (a menu step or the hotkey changes it).
    A draw may be missing after the mini map's switch or a hotkey press, as with two presses in one frame.
    The first run is fixed: a press right after the mini map's switch, Centre still drawn."""
    rng = random.Random(seed)
    yield "0 L1;S0;D;S1;H;D"
    for seq in range(1, count):
        ops = [f"L{rng.randrange(4)}", f"S{rng.randrange(2)}", "D"]
        for _ in range(rng.randrange(1, 12)):
            kind = rng.choice(("S", "C", "C", "H", "D"))
            if kind == "S":
                ops += [f"S{rng.randrange(2)}"] + ["D"] * rng.randrange(2)
            elif kind == "C":
                ops += [f"C{rng.randrange(4)}", "D"]
            elif kind == "H":
                ops += ["H"] + ["D"] * rng.randrange(2)
            else:
                ops.append("D")
        yield f"{seq} " + ";".join(ops)


class Game:
    """game.exe with the registry's one value."""

    def __init__(self, exe=None):
        """Hook the registry and the cel loader."""
        e = self.e = checked_emu.CheckedEmu(exe=exe)
        self.saved = 0

        def read(e):
            """FUN_00414f10(app, key, 0, out)."""
            if e.arg(1) == FADE_KEY:
                e.w32(e.arg(3), self.saved)
                return 1
            return 0

        def write(e):
            """FUN_004150e0(app, key, 0, value)."""
            if e.arg(1) == FADE_KEY:
                self.saved = e.arg(3)
            return 0

        e.hook(0x414F10, read, 4)
        e.hook(0x4150E0, write, 4)
        e.hook(0x45A2B0, lambda e: 0, 0)

    def drawn(self):
        """0x7a51a8."""
        return self.e.r32(0x7A51A8)

    def answer(self, line):
        """A case's ops, the two values after each."""
        seq, ops = line.split()
        e, out = self.e, [seq]
        for address in (0x7A5150, 0x7A51A8, 0x7A51AC):     # a fresh process
            e.w32(address, 0)
        for op in ops.split(";"):
            if op[0] == "L":
                self.saved = int(op[1:])
                e.call(0x45A4C0)
            elif op[0] == "S":
                e.w32(0x7A5150, int(op[1:]))
            elif op[0] == "C":
                value = int(op[1:])
                if value == self.drawn():
                    value = (value + 1) % 4
                e.call(0x4576F0, ecx=value)
            elif op[0] == "H":
                e.call(0x468A70)
            else:
                e.call(0x4576C0)
            out.append(f"{self.drawn()},{self.saved}")
        return " ".join(out)


def model(line, mutant=None):
    """The reading: the witness the mutation check compares."""
    seq, ops = line.split()
    out, mini, drawn, chosen, saved = [seq], 0, 0, 0, 0

    def choose(value):
        """FUN_004576f0."""
        nonlocal drawn, chosen, saved
        if mini and value == 1 and mutant != "choice_keeps_centre":
            value = 0 if chosen else 2
        drawn = chosen = saved = value

    def ask():
        """FUN_004576c0, answering the value."""
        nonlocal drawn, saved
        value = drawn
        if mini and value == 1:
            value = 0 if chosen else 2
            if mutant != "rewrite_not_kept":
                drawn = value
            if mutant == "rewrite_saved":
                saved = value
        return value

    for op in ops.split(";"):
        if op[0] == "L":
            drawn = saved = int(op[1:])
            if mutant == "chosen_from_load":
                chosen = drawn
        elif op[0] == "S":
            mini = int(op[1:])
        elif op[0] == "C":
            value = int(op[1:])
            choose((value + 1) % 4 if value == drawn else value)
        elif op[0] == "H":
            choose(((drawn if mutant == "hotkey_skips_rewrite" else ask()) + 1) % 4)
        else:
            ask()
        out.append(f"{drawn},{saved}")
    return " ".join(out)


def mutation_check(exe=None):
    """A baseline run against the reading, then each mutant must be caught."""
    game = Game(exe)
    cases = list(gen(2000, 3))
    got = [game.answer(case) for case in cases]
    wrong = [(c, g, model(c)) for c, g in zip(cases, got) if g != model(c)]
    need(not wrong, f"game.exe differs from the reading ({len(wrong)}): {wrong[:2]}")
    print(f"ok: {len(cases)} automap fade runs")
    for mutant in MUTANTS:
        caught = sum(g != model(c, mutant) for g, c in zip(got, cases))
        need(caught, f"mutant {mutant} was not caught")
        print(f"caught: {mutant}: {caught} runs")


def inc(count, seed, exe=None):
    """Print the test's fixture."""
    game = Game(exe)
    print(f"// game.exe's fade values (tools/emu/automap_fade.py inc {count} {seed}): a case line, then drawn,saved after each op.")
    for case in gen(count, seed):
        print(f'    {{ "{case}",\n      "{game.answer(case)}" }},')


def main():
    """Run the command line's verb (the module docstring lists them)."""
    args = sys.argv[1:]
    exe = None
    if "--exe" in args:
        at = args.index("--exe")
        exe = args[at + 1]
        del args[at:at + 2]
    if args == ["--mutation-check"]:
        mutation_check(exe)
    elif len(args) == 3 and args[0] == "inc":
        inc(int(args[1]), int(args[2]), exe)
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()
