# SPDX-License-Identifier: GPL-3.0-or-later
"""When Frenzy's charge goes on (FUN_005d8e00, its do), by game.exe's own code.

    export D2_MPQ_DIR=/path/to/d2
    uv run python frenzy_do.py --mutation-check
    uv run python frenzy_do.py inc > ../../tests/frenzy_do_cases.inc

A planted Skills row (nothing loaded from the MPQs). FUN_005d8e00 runs whole, with the state put FUN_005d8c70, the
strike FUN_005d8b10 and the skill node's flag (FUN_00644560 writes it, FUN_006444a0 reads it) real. A case drives one
player through six do events, the frame index even (first hand) and odd (second hand) in turn; the to-hit roll
FUN_0057ec10 answers the case's `hits`, and on an odd frame the search FUN_0056bd10 for another unit finds none for
the events in `alone`. Hooked: the current target (FUN_00553540), the weapon and resolve calls (FUN_0057d4f0,
FUN_0057c9f0, FUN_00580310, FUN_00580380, FUN_0057dbf0, FUN_0056e0c0, FUN_00620c10, FUN_0056e510), the to-hit
rating (FUN_006449f0), the calcs (FUN_00646ca0), the skill list (FUN_00620250), the one stat list (as
frenzy_state.py), the state bits, the event filed and the aurastats' put (FUN_005c6cc0).

A case line is `level hits alone`, then the charges on the unit after each of the six events (-1 no state).

Not covered: what the hooked functions do; whether FUN_0057dbf0 / FUN_0057d4f0 clear the record's hit bit (a
block or a dodge) before the flag is written.
"""
# gaps-runs: 005d8e00 005d8c70 005d8b10 006444a0 00644560 00681ef0
import random
import sys

from unicorn.x86_const import UC_X86_REG_EIP

import emu

DO = 0x5D8E00
ROW = 0x23C
STATE, FRAME, LIST_STAT, NODE_FLAG = 0x3A, 7000, 0xA9, 0x18
EVENTS = 6
MUTANTS = {
    "flag_stays_on_a_miss": (0x5D8C5A, "6a00", "6a01"),
    "hit_sets_no_flag": (0x5D8C44, "6a01", "6a00"),
    "no_put_on_the_second_hand": (0x5D8EAE, "e8bdfdffff", "83c4089090"),
    "no_put_on_the_first_hand": (0x5D8E66, "e805feffff", "83c4089090"),
}


def need(cond, what):
    """Stop the run on something the reading doesn't expect."""
    if not cond:
        raise SystemExit(f"frenzy_do: {what}")


class Game:
    """game.exe with a planted Skills row, one player, one skill node and one stat list."""

    def __init__(self):
        """Plant the tables and the hooks."""
        e = self.e = emu.Emu()
        tables = e.alloc(0x1000)
        e.w32(0x744304, tables)
        self.row = e.alloc(ROW)
        e.w32(tables + 0xB98, self.row)
        e.w32(tables + 0xBA0, 1)
        e.w32(tables + 0xC4, 0x100)                                    # states
        self.game, self.unit, self.node, self.list, self.foe, self.other = (e.alloc(0x200) for _ in range(6))
        self.now = {}

        def set_stat(e):
            """FUN_00627150(list, stat, value, param): the charges."""
            need((e.arg(0), e.arg(1)) == (self.list, LIST_STAT), "set args")
            self.now["charges"] = e.arg(2)
            return 0

        def make(e):
            """FUN_006251f0: a new list."""
            self.now["charges"] = 0
            return self.list

        e.hook(0x553540, lambda e: self.foe, 2)
        e.hook(0x57D4F0, lambda e: 0, 2)
        e.hook(0x57C9F0, lambda e: 0, 1)
        e.hook(0x580310, lambda e: 0, 0)
        e.hook(0x580380, lambda e: 0, 0)
        e.hook(0x56E510, lambda e: 6, 0)
        e.hook(0x56BD10, lambda e: 0 if self.now["alone"] else self.other, 6)
        e.hook(0x620C10, lambda e: 0, 2)
        e.hook(0x6449F0, lambda e: 100, 3)
        e.hook(0x57EC10, lambda e: int(self.now["hit"]), 3)
        e.hook(0x646CA0, lambda e: 100000, 4)
        e.hook(0x56E0C0, lambda e: 0, 2)
        e.hook(0x57DBF0, lambda e: 0, 3)
        e.hook(0x620250, lambda e: self.node, 1)
        e.hook(0x6256B0, lambda e: self.list if self.now["charges"] >= 0 else 0, 2)
        e.hook(0x6251F0, make, 5)
        e.hook(0x6252D0, lambda e: 0, 2)
        e.hook(0x625CE0, lambda e: 0, 2)
        e.hook(0x626E10, lambda e: 0, 3)
        e.hook(0x627150, set_stat, 4)
        e.hook(0x625D00, lambda e: self.now["charges"], 3)
        e.hook(0x6260B0, lambda e: 0, 2)
        e.hook(0x639DB0, lambda e: 0, 3)
        e.hook(0x639E30, lambda e: 0, 3)
        e.hook(0x5417D0, lambda e: 0, 4)
        e.hook(0x5C6CC0, lambda e: 0, 3)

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

    def run(self, case):
        """The charges after each of the six events."""
        level, hits, alone = case
        e, row = self.e, self.row
        e.mu.mem_write(row, bytes(ROW))
        e.w32(row + 0x60, 0x1001)                                     # auralencalc
        e.mu.mem_write(row + 0x80, STATE.to_bytes(2, "little"))
        e.w32(self.game + 0xA8, FRAME)
        e.w32(self.node + NODE_FLAG, 0)
        self.now = {"charges": -1, "hit": False, "alone": False}
        out = []
        for event in range(EVENTS):
            self.now["hit"] = bool(hits >> event & 1)
            self.now["alone"] = bool(alone >> event & 1)
            e.w32(self.unit + 0x38, event << 8)
            e.w32(self.unit + 0xC4, 0)
            e.call(DO, 0, level, ecx=self.game, edx=self.unit, limit=100_000)
            need(e.mu.reg_read(UC_X86_REG_EIP) == emu.RET_MAGIC, "the do did not return")
            need(bool(e.r32(self.unit + 0xC4) & 0x40) == bool(event & 1), "the second hand's flag")
            out.append(self.now["charges"])
        return tuple(out)


def model(case):
    """The reading: a charge goes on at the do after a landed blow, hit or miss; the flag is the last blow struck."""
    level, hits, alone = case
    charges, flag, out = -1, False, []
    for event in range(EVENTS):
        if flag:
            charges = min(max(charges, 0) + 1, level)
        if not (event & 1 and alone >> event & 1):
            flag = bool(hits >> event & 1)
        out.append(charges)
    return tuple(out)


def cases(count, seed):
    """(level, hits, alone): every hit pattern at levels 1, 3 and 20, alone on the second event, then random."""
    out = [(level, hits, 0) for level in (1, 3, 20) for hits in range(1 << EVENTS)]
    out += [(3, hits, 0b101010) for hits in range(1 << EVENTS)]
    rand = random.Random(seed)
    while len(out) < count:
        out.append((rand.randrange(1, 21), rand.randrange(1 << EVENTS), rand.randrange(1 << EVENTS)))
    return out


def main():
    """Check the reading, then its mutants; or print the test's cases."""
    game = Game()
    if "inc" in sys.argv[1:]:
        print("// Stock game.exe 1.14d, FUN_005d8e00 (Frenzy's do); generated by tools/emu/frenzy_do.py.")
        print("// level, hits (bit per event), alone (bit per event), then the charges after each of six events")
        for case in cases(256, 0):
            print("    { " + ", ".join(str(v) for v in case) + ", { " + ", ".join(str(v) for v in game.run(case)) + " } },")
        return
    all_cases = cases(2000, 1)
    differ = sum(game.run(case) != model(case) for case in all_cases)
    need(differ == 0, f"{differ} of {len(all_cases)} cases differ")
    print(f"ok: {len(all_cases)} FUN_005d8e00 runs of {EVENTS} events as the reading says")
    if "--mutation-check" in sys.argv[1:]:
        for mutant in MUTANTS:
            undo = game.patch(mutant)
            caught = sum(game.run(case) != model(case) for case in all_cases)
            undo()
            need(caught > 0, f"mutant {mutant} not caught")
            print(f"ok: mutant {mutant} caught ({caught} cases)")


if __name__ == "__main__":
    main()
