# SPDX-License-Identifier: GPL-3.0-or-later
"""What Impale's start puts in its blow (FUN_005dab40), by game.exe's own code.

    uv run python impale_start.py --mutation-check
    uv run python impale_start.py inc > ../../tests/impale_start_cases.inc

A planted Skills row (nothing loaded from the MPQs). FUN_005dab40 runs whole with the skill's rating FUN_006449f0 for
real. Hooked: the target (FUN_00553540) and whether it is a foe (FUN_00554200), the to-hit roll (FUN_0057ec10), the
calcs (FUN_00646ca0), the physical damage (FUN_0057b420: its damage % and SrcDam), the element's damage
(FUN_0056e0c0), the weapon (FUN_00535bc0, FUN_00629930), the wear (FUN_005daa40, ama_impale_wear.py) and the record
filed (FUN_0057dbf0).

A case line is `level tohit levtohit calc1 calc4 etype srcdam found foe hit result_flags`, then `started rating ed
srcdam_used etype_set conv wears`: rating the to-hit bonus rolled against, ed the damage % of the physical, etype_set
the record's element (0 none) and conv its percent (calc4), wears whether FUN_005daa40 ran.
"""
# gaps-runs: 005dab40 006449f0 00681ef0
import random
import sys

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EIP

import emu

START = 0x5DAB40
ROW = 0x23C
MUTANTS = {
    "row_flags_instead_of_calc1": (0x5DABE0, "38010000", "30010000"),
    "no_foe_test": (0x5DAB9D, "0f8420010000", "909090909090"),
    "wears_on_a_miss": (0x5DABD5, "0f84c3000000", "909090909090"),
    "element_at_zero": (0x5DAC2D, "7e09", "7c09"),
    "percent_from_calc1": (0x5DAC19, "8b8b44010000", "8b8b38010000"),
}


def need(cond, what):
    """Stop the run on something the reading doesn't expect."""
    if not cond:
        raise SystemExit(f"impale_start: {what}")


class Game:
    """game.exe with a planted Skills row."""

    def __init__(self):
        """Plant the tables and the hooks."""
        e = self.e = emu.Emu()
        tables = e.alloc(0x1000)
        e.w32(0x744304, tables)
        self.row = e.alloc(ROW)
        e.w32(tables + 0xB98, self.row)
        e.w32(tables + 0xBA0, 1)
        self.game, self.unit, self.foe, self.weapon = (e.alloc(0x200) for _ in range(4))
        self.now, self.seen = {}, {}

        def physical(e):
            """FUN_0057b420(ECX unit, EDX 1; 0, 0, 0, damage %, 0, SrcDam)."""
            need(e.mu.reg_read(UC_X86_REG_EDX) == 1, "physical's flag")
            self.seen["ed"], self.seen["srcdam"] = e.arg(3), e.arg(5) & 0xFF
            return 0

        def filed(e):
            """FUN_0057dbf0(ECX game, EDX unit; target, record, 0x80)."""
            need((e.mu.reg_read(UC_X86_REG_ECX), e.mu.reg_read(UC_X86_REG_EDX)) == (self.game, self.unit), "record regs")
            need((e.arg(0), e.arg(2)) == (self.foe, 0x80), "record args")
            record = e.view("damage", e.arg(1))
            self.seen["etype"], self.seen["conv"] = record.conv_etype, record.conv_pct
            return 0

        def wear(e):
            """FUN_005daa40(game, calc2, calc3)."""
            self.seen["wears"] = 1
            return 0

        e.hook(0x553540, lambda e: self.foe if self.now["found"] else 0, 2)
        e.hook(0x554200, lambda e: self.now["foe"], 1)
        e.hook(0x57EC10, lambda e: self.roll(e), 3)
        e.hook(0x646CA0, lambda e: self.now["calcs"].get(e.arg(1), 0), 4)
        e.hook(0x57B420, physical, 6)
        e.hook(0x56E0C0, lambda e: 0, 2)
        e.hook(0x535BC0, lambda e: self.weapon, 0)
        e.hook(0x629930, lambda e: 1, 1)
        e.hook(0x5DAA40, wear, 3)
        e.hook(0x57DBF0, filed, 3)

    def roll(self, e):
        """FUN_0057ec10(ECX game, EDX unit; target, rating, 0): the case's hit."""
        self.seen["rating"] = e.arg(1)
        return self.now["hit"]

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
        """(started, rating, ed, srcdam, etype, conversion %, wears); zeros for what never ran."""
        level, tohit, levtohit, calc1, calc4, etype, srcdam, found, foe, hit, flags = case
        e, row = self.e, self.row
        e.mu.mem_write(row, bytes(ROW))
        e.mu.mem_write(row + 0x12E, flags.to_bytes(2, "little"))
        e.w32(row + 0x130, flags)
        for offset, value in ((0x138, 0x1001), (0x13C, 0x1002), (0x140, 0x1003), (0x144, 0x1004)):
            e.w32(row + offset, value)
        e.w32(row + 0x198, tohit)
        e.w32(row + 0x19C, levtohit)
        e.w32(row + 0x1A0, 0xFFFFFFFF)
        e.mu.mem_write(row + 0x1A5, bytes([srcdam]))
        e.mu.mem_write(row + 0x1DC, bytes([etype]))
        self.now = {"found": found, "foe": foe, "hit": hit, "calcs": {0x1001: calc1, 0x1002: 30, 0x1003: 2, 0x1004: calc4}}
        self.seen = {"rating": 0, "ed": 0, "srcdam": 0, "etype": 0, "conv": 0, "wears": 0}
        done = e.call(START, 0, level, ecx=self.game, edx=self.unit, limit=100_000)
        need(e.mu.reg_read(UC_X86_REG_EIP) == emu.RET_MAGIC, "the start did not return")
        seen = self.seen
        return (done, seen["rating"], seen["ed"], seen["srcdam"], seen["etype"], seen["conv"], seen["wears"])


def model(case):
    """The reading: a foe only; calc1 and SrcDam on a hit, calc4 of the row's element above 0; a hit wears."""
    level, tohit, levtohit, calc1, calc4, etype, srcdam, found, foe, hit, _ = case
    if not (found and foe):
        return (0, 0, 0, 0, 0, 0, 0)
    rating = tohit + (level - 1) * levtohit
    if not hit:
        return (1, rating, 0, 0, 0, 0, 0)
    element = etype if etype and calc4 > 0 else 0
    return (1, rating, calc1, srcdam, element, calc4 if element else 0, 1)


def cases(count, seed):
    """Random rows and outcomes; no ResultFlags or HitFlags in the frozen ones (the game's row has none)."""
    rand = random.Random(seed)
    out = []
    while len(out) < count:
        out.append((rand.randrange(1, 31), rand.randrange(0, 100), rand.randrange(0, 20), rand.randrange(1, 800),
                    rand.choice((0, rand.randrange(1, 100))), rand.choice((0, 0, 1, 2, 3, 4, 5)), 128,
                    int(rand.random() < 0.9), int(rand.random() < 0.85), int(rand.random() < 0.7), 0))
    return out


def main():
    """Check the reading, then its mutants; or print the test's cases."""
    game = Game()
    if "inc" in sys.argv[1:]:
        print("// Stock game.exe 1.14d, FUN_005dab40 (Impale's start); generated by tools/emu/impale_start.py.")
        print("// level, tohit, levtohit, calc1, calc4, etype, srcdam, found, foe, hit, row flags, then started,")
        print("// rating, damage %, SrcDam, record element, conversion %, worn")
        for case in [case for case in cases(400, 20261231) if case[7] and case[8]][:120]:      # a start d2d swings
            print("    { " + ", ".join(str(v) for v in case + game.start(case)) + " },")
        return
    rand = random.Random(2)
    all_cases = [case[:-1] + (rand.choice((0, 8, 0x40)),) for case in cases(2000, 1)]

    def differ():
        return sum(game.start(case) != model(case) for case in all_cases)

    wrong = differ()
    need(wrong == 0, f"{wrong} of {len(all_cases)} cases differ")
    print(f"ok: {len(all_cases)} FUN_005dab40 starts as the reading says")
    if "--mutation-check" in sys.argv[1:]:
        for mutant in MUTANTS:
            undo = game.patch(mutant)
            caught = differ()
            undo()
            need(caught > 0, f"mutant {mutant} not caught")
            print(f"ok: mutant {mutant} caught ({caught} cases)")


if __name__ == "__main__":
    main()
