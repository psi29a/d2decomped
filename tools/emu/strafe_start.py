# SPDX-License-Identifier: GPL-3.0-or-later
"""Strafe's start (FUN_005dacd0): how many arrows it stores, by game.exe's own code.

    export D2_MPQ_DIR=/path/to/d2
    uv run python strafe_start.py --mutation-check
    uv run python strafe_start.py inc > ../../tests/strafe_start_cases.inc

The start runs whole on a planted Skills row. Hooked: the skill list (FUN_00620250), the ammo check
(FUN_0056c4e0), the calcs (FUN_00646ca0: aurarange, calc3, calc1 by the field passed), the clicked unit
(FUN_00553540), the two walks of the monsters within aurarange (FUN_0056bc80 counting them for a clicked unit,
FUN_0056bd10 picking one and counting with none), what it stores (FUN_00644560, FUN_006445a0, FUN_006445e0),
FUN_0056c3f0 and, with no ammo, FUN_00580310 / FUN_00580380.

A case line is `monsters calc1 calc3 clicked`, then the arrows stored.

Not covered: what the walks take and pick, the ammo check.
"""
# gaps-runs: 005dacd0
import random
import sys

from unicorn.x86_const import UC_X86_REG_EIP

import emu

START = 0x5DACD0
ROW = 0x23C
MUTANTS = {
    "floor_is_calc1": (0x5DADC8, "7e05", "9090"),                     # the floor always calc1
    "no_floor": (0x5DADE0, "7f09", "eb09"),                           # jg -> jmp: the count under the floor kept
    "floor_from_calc2": (0x5DAD9C, "8b9640010000", "8b963c010000"),
    "no_cap": (0x5DADDC, "7d08", "eb02"),                             # the count over calc1 kept
}


def need(cond, what):
    """Stop the run on something the reading doesn't expect."""
    if not cond:
        raise SystemExit(f"strafe_start: {what}")


class Game:
    """game.exe with a planted Skills row and the start's callees hooked."""

    def __init__(self):
        """Plant the tables and the hooks."""
        e = self.e = emu.Emu()
        tables = e.alloc(0x1000)
        e.w32(0x744304, tables)
        self.row = e.alloc(ROW)
        e.w32(tables + 0xB98, self.row)
        e.w32(tables + 0xBA0, 1)
        self.game, self.unit, self.node, self.target, self.picked = (e.alloc(0x200) for _ in range(5))
        self.now = {}

        def calc(e):
            """FUN_00646ca0(unit, calc, skill, level)."""
            need((e.arg(0), e.arg(2), e.arg(3)) == (self.unit, 0, 1), "calc args")
            return self.now["calcs"].get(e.arg(1), 0) & 0xFFFFFFFF

        def count_walk(e):
            """FUN_0056bc80(ECX game, EDX unit; 0, 0, radius, flags 3): how many it walks."""
            need((e.arg(2), e.arg(3)) == (30, 3), "count walk args")
            return self.now["monsters"]

        def pick_walk(e):
            """FUN_0056bd10(ECX game, EDX unit; 0, 0, radius, flags 3, -1, &count): one of them, and how many."""
            need((e.arg(2), e.arg(3), e.arg(4)) == (30, 3, 0xFFFFFFFF), "pick walk args")
            e.w32(e.arg(5), self.now["monsters"])
            return self.picked if self.now["monsters"] else 0

        def store(e):
            """FUN_00644560(node, value): the arrows."""
            need(e.arg(0) == self.node, "store args")
            self.now["stored"] = e.arg(1)
            return 0

        e.hook(0x620250, lambda e: self.node, 1)
        e.hook(0x56C4E0, lambda e: 1, 0)
        e.hook(0x646CA0, calc, 4)
        e.hook(0x553540, lambda e: self.target if self.now["clicked"] else 0, 2)
        e.hook(0x56BC80, count_walk, 4)
        e.hook(0x56BD10, pick_walk, 6)
        e.hook(0x644560, store, 2)
        e.hook(0x6445A0, lambda e: 0, 2)
        e.hook(0x6445E0, lambda e: 0, 2)
        e.hook(0x56C3F0, lambda e: 0, 0)

    def patch(self, mutant):
        """Change game.exe's bytes for a mutant; returns the undo."""
        addr, old, new = MUTANTS[mutant]
        old, new = bytes.fromhex(old), bytes.fromhex(new)
        need(self.e.read(addr, len(old)) == old, f"{mutant}: bytes at {addr:x} are {self.e.read(addr, len(old)).hex()}")

        def write(data):
            self.e.mu.mem_write(addr, data)
            self.e.mu.ctl_remove_cache(addr, addr + len(data))

        write(new)
        return lambda: write(old)

    def start(self, case):
        """One start: the arrows it stored."""
        monsters, calc1, calc3, clicked = case
        e, row = self.e, self.row
        e.mu.mem_write(row, bytes(ROW))
        e.w32(row + 0x64, 0x1001)                                     # aurarangecalc, calc1..3 by their "pointers"
        e.w32(row + 0x138, 0x1002)
        e.w32(row + 0x13C, 0x1003)
        e.w32(row + 0x140, 0x1004)
        self.now = {"monsters": monsters, "clicked": clicked, "stored": None,
                    "calcs": {0x1001: 30, 0x1002: calc1, 0x1003: 99, 0x1004: calc3}}
        done = e.call(START, 0, 1, ecx=self.game, edx=self.unit, limit=100_000)
        need(e.mu.reg_read(UC_X86_REG_EIP) == emu.RET_MAGIC and done == 1, "the start did not return 1")
        stored = self.now["stored"]
        return stored - (1 << 32) if stored & 0x80000000 else stored


def model(case):
    """The reading: the monsters there, at least min(calc3, calc1), at most calc1."""
    monsters, calc1, calc3, _ = case
    return min(max(monsters, min(calc3, calc1)), calc1)


def cases(count, seed):
    """(monsters, calc1, calc3, clicked): every small combination, then random."""
    out = [(m, hi, lo, c) for m in (0, 1, 2, 5, 9, 10, 11) for hi, lo in ((10, 2), (5, 5), (3, 7), (1, 1), (24, 2))
           for c in (0, 1)]
    rand = random.Random(seed)
    while len(out) < count:
        out.append((rand.randrange(0, 60), rand.randrange(1, 40), rand.randrange(1, 40), rand.randrange(2)))
    return out


def main():
    """Check the reading, then its mutants; or print the test's cases."""
    game = Game()
    if "inc" in sys.argv[1:]:
        print("// Stock game.exe 1.14d, FUN_005dacd0 (Strafe's start); generated by tools/emu/strafe_start.py.")
        print("// monsters within aurarange, calc1, calc3, a unit clicked, then the arrows stored")
        for case in cases(150, 20261231):
            print("    { " + ", ".join(str(v) for v in case + (game.start(case),)) + " },")
        return
    all_cases = cases(3000, 1)
    differ = sum(game.start(case) != model(case) for case in all_cases)
    need(differ == 0, f"{differ} of {len(all_cases)} cases differ")
    print(f"ok: {len(all_cases)} FUN_005dacd0 starts as the reading says")
    if "--mutation-check" in sys.argv[1:]:
        for mutant in MUTANTS:
            undo = game.patch(mutant)
            caught = sum(game.start(case) != model(case) for case in all_cases)
            undo()
            need(caught > 0, f"mutant {mutant} not caught")
            print(f"ok: mutant {mutant} caught ({caught} cases)")


if __name__ == "__main__":
    main()
