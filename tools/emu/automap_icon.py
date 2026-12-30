# SPDX-License-Identifier: GPL-3.0-or-later
"""Where a unit's automap icon goes, by game.exe's own FUN_00457e80.

    export D2_MPQ_DIR=/path/to/d2
    uv run python automap_icon.py --mutation-check
    uv run python automap_icon.py inc 120 1 > ../../tests/automap_icon_cases.inc   # test_automap_icon's fixture

The unit is in EBX, the stack holds the cel and the list's root. FUN_00457c30 and FUN_00457b00 run for real;
hooked: the unit's client px (FUN_00620650, FUN_006206b0), the chunk pool's allocator, and the assert's call site
(FUN_00408090), which stops the run. Which units come here (FUN_00458dc0) isn't run.

A case line is `seq cel px py`; an answer `seq cel,x,y`, or `seq fatal` past a signed word.
"""
# gaps-runs: FUN_00457e80 FUN_00457c30 FUN_00457b00
import random
import struct
import sys

import checked_emu

MUTANTS = ("floor_division", "no_offset", "unsigned_range")


class Fatal(Exception):
    """game.exe's assert."""


def need(cond, what):
    """Stop the run on something the reading doesn't expect."""
    if not cond:
        raise SystemExit(f"automap_icon: {what}")


def cdiv(a, b):
    """C's signed division, toward zero."""
    return int(a / b)


def gen(count, seed, placed=False):
    """Client px of both signs, round zero, and past a signed word after the division. `placed`: ones a level can hold."""
    rng = random.Random(seed)
    for seq in range(count):
        def spot():
            """One axis."""
            if placed or rng.random() < 0.5:
                return rng.randrange(-60000, 60000)
            if rng.random() < 0.5:
                return rng.randrange(-60, 60)
            return rng.choice((-1, 1)) * (327680 + rng.randrange(-60, 60))
        if placed:
            cel = rng.randrange(1, 1500)     # d2d skips cel 0
        else:
            cel = rng.randrange(1500) if rng.random() < 0.9 else rng.choice((32767, 32768, -32768, -32769))
        yield f"{seq} {cel} {spot()} {spot()}"


class Game:
    """game.exe with one unit and an empty tree."""

    def __init__(self, exe=None):
        """Hook the unit's place, the pool and the assert."""
        e = self.e = checked_emu.CheckedEmu(exe=exe)
        self.now = (0, 0)
        chunk, self.root, self.unit = e.alloc(0x2804), e.alloc(4), e.alloc(0x100)
        self.chunk = chunk

        def fatal(e):
            """FUN_00408090, the assert's first call."""
            raise Fatal

        e.hook(0x40B380, lambda e: chunk, 2)
        e.hook(0x620650, lambda e: self.now[0] & 0xFFFFFFFF, 1)
        e.hook(0x6206B0, lambda e: self.now[1] & 0xFFFFFFFF, 1)
        e.hook(0x408090, fatal, 0)

    def answer(self, line):
        """The cell one icon adds."""
        seq, cel, x, y = map(int, line.split())
        e = self.e
        self.now = (x, y)
        e.w32(0x7A5158, 0)
        e.w32(0x7A515C, 0)
        e.w32(self.root, 0)
        e.mu.mem_write(self.chunk, bytes(0x2804))
        try:
            e.call(0x457E80, cel & 0xFFFFFFFF, self.root, regs={"ebx": self.unit})
        except Fatal:
            return f"{seq} fatal"
        node = e.r32(self.root)
        need(node, "no cell")
        return f"{seq} " + ",".join(map(str, struct.unpack("<hhh", e.read(node + 4, 6))))


def model(line, mutant=None):
    """The reading: the witness the mutation check compares."""
    seq, cel, x, y = map(int, line.split())
    divide = (lambda a: a // 10) if mutant == "floor_division" else (lambda a: cdiv(a, 10))
    across, down = divide(x), divide(y)
    add = (0, 0) if mutant == "no_offset" else (1, -3)
    low, high = (-65536, 65535) if mutant == "unsigned_range" else (-32768, 32767)
    at_x, at_y = across + 1, down - 3
    if not (low <= at_x <= high and low <= at_y <= high and low <= cel <= high):
        return f"{seq} fatal"
    word = lambda v: (v + 0x8000) % 0x10000 - 0x8000
    return f"{seq} {word(cel)},{word(across + add[0])},{word(down + add[1])}"


def mutation_check(exe=None):
    """A baseline run against the reading, then each mutant must be caught."""
    game = Game(exe)
    cases = list(gen(3000, 3))
    got = [game.answer(case) for case in cases]
    wrong = [(c, g, model(c)) for c, g in zip(cases, got) if g != model(c)]
    need(not wrong, f"game.exe differs from the reading ({len(wrong)}): {wrong[:3]}")
    print(f"ok: {len(cases)} automap icon cases, {sum('fatal' in g for g in got)} fatal")
    for mutant in MUTANTS:
        caught = sum(g != model(c, mutant) for g, c in zip(got, cases))
        need(caught, f"mutant {mutant} was not caught")
        print(f"caught: {mutant}: {caught} cases")


def inc(count, seed, exe=None):
    """Print the test's fixture."""
    game = Game(exe)
    print(f"// game.exe's FUN_00457e80 (tools/emu/automap_icon.py inc {count} {seed}): a case line, then the cell.")
    for case in gen(count, seed, placed=True):
        print(f'    {{ "{case}", "{game.answer(case)}" }},')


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
