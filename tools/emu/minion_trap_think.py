# SPDX-License-Identifier: GPL-3.0-or-later
# gaps-runs: 005e2610 005fba60
"""Two short thinks, game.exe's answers for d2d's: special AI 14's (FUN_005e2610) and Trap-Melee's (FUN_005fba60).

    uv run python minion_trap_think.py                                  # run the cases, compare with the committed file
    uv run python minion_trap_think.py inc 200 7 > ../../tests/minion_trap_think_cases.inc
    uv run python minion_trap_think.py --mutation-check

Real: both thinks, their seed steps included. Hooked (the acts): FUN_005dec80 (walk at the target), FUN_005ddf90 (a
mode at the target: 4 A1, 5 A2), FUN_005de080 (stand). The params block: +8 the target, +0x18 in melee, +0x1c the
MonStats row (aip1 / aip2 at +0x56 / +0x5c by difficulty, the game's +0x6d).

A case line: `think difficulty melee aip1 aip2 seed_low seed_high | act argument | low high` (act: walk, mode, stand).
d2d replays it in tests/monsters/test_minion_trap_think.cpp (rules::minion_melee_think, and the Trap-Melee think).
"""
import os
import random
import sys

import emu

THINKS = {14: 0x5E2610, 87: 0x5FBA60}           # special AI 14, MonAI row 87
WALK, MODE, STAND = 0x5DEC80, 0x5DDF90, 0x5DE080
# Byte patches the cases must notice: FUN_005e2610's two thresholds and its second step before the A2.
MUTANTS = {"melee_89": (0x5E2651, b"\x59"), "walk_95": (0x5E26A7, b"\x5f"), "no_second_step": (0x5E2667, b"\x90\x90\x90")}
USAGE = "usage: minion_trap_think.py [inc N SEED | --mutation-check]"
CASES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "../../tests/minion_trap_think_cases.inc")


def gen(count, seed):
    """Deterministic cases, half of each think."""
    rng = random.Random(seed)
    return [(14 if index % 2 else 87, rng.randrange(3), rng.randrange(2), rng.randrange(101), rng.randrange(1, 60),
             rng.getrandbits(32), rng.getrandbits(32)) for index in range(count)]


class Rig:
    """One emulator with the game, monster, params block and MonStats row."""
    def __init__(self, mutant=None):
        """A fresh Emu with the acts hooked, patched by a mutant."""
        e = self.e = emu.Emu()
        if mutant:
            at, patch = MUTANTS[mutant]
            e.mu.mem_write(at, patch)
        self.game, self.unit, self.params, self.stats, self.target = (e.alloc(0x200) for _ in range(5))
        self.acts = []
        e.hook(WALK, lambda e: self.act("walk", e.arg(0), 0), 2)
        e.hook(MODE, lambda e: self.act("mode", e.arg(1), e.arg(0)), 2)
        e.hook(STAND, lambda e: self.acts.append(("stand", e.arg(0))) or 0, 1)

    def act(self, name, target, argument):
        """Record an act, which must be at the target."""
        if target != self.target:
            raise RuntimeError(f"{name} at {target:#x}, not the target")
        self.acts.append((name, argument))
        return 0

    def run(self, case):
        """(act, argument, seed low, seed high)."""
        think, difficulty, melee, aip1, aip2, low, high = case
        e = self.e
        e.mu.mem_write(self.game + 0x6D, bytes([difficulty]))
        e.w32(self.unit + 0x20, low)
        e.w32(self.unit + 0x24, high)
        e.w32(self.params + 8, self.target)
        e.w32(self.params + 0x18, melee)
        e.w32(self.params + 0x1C, self.stats)
        for at, value in ((0x56, aip1), (0x5C, aip2)):
            e.mu.mem_write(self.stats + at + 2 * difficulty, value.to_bytes(2, "little"))
        self.acts = []
        e.call(THINKS[think], self.params, ecx=self.game, edx=self.unit, limit=100_000)
        if len(self.acts) != 1:
            raise RuntimeError(f"{case}: acts {self.acts}")
        return (*self.acts[0], e.r32(self.unit + 0x20), e.r32(self.unit + 0x24))


def line(case, outcome):
    """The case and game.exe's outcome as a case-file line."""
    act, argument, low, high = outcome
    return " ".join(map(str, case)) + f" | {act} {argument} | {low} {high}"


def differences(rows, mutant=None):
    """How many lines game.exe (patched by a mutant) no longer gives."""
    rig = Rig(mutant)
    return sum(line(tuple(map(int, row.split("|")[0].split())), rig.run(tuple(map(int, row.split("|")[0].split())))) != row
               for row in rows)


def main(args):
    """inc writes the case file; else compare with it, and with --mutation-check the mutants."""
    if args[:1] == ["inc"] and len(args) == 3:
        rig = Rig()
        print("// tools/emu/minion_trap_think.py inc: game.exe's FUN_005e2610 and FUN_005fba60, a case a line.")
        for case in gen(int(args[1]), int(args[2])):
            print(f'"{line(case, rig.run(case))}",')
        return 0
    if args not in ([], ["--mutation-check"]):
        sys.exit(USAGE)
    with open(CASES, encoding="utf-8") as cases:
        rows = [row.strip()[1:-2] for row in cases if row.startswith('"')]
    bad = differences(rows)
    if bad or not rows:
        print(f"FAIL: {bad} of {len(rows)} cases differ from game.exe")
        return 1
    print(f"ok: {len(rows)} thinks")
    if args:
        for mutant in MUTANTS:
            caught = differences(rows, mutant)
            if not caught:
                print(f"FAIL: mutant {mutant} was not caught")
                return 1
            print(f"caught: {mutant}: {caught} cases")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
