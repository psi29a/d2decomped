# SPDX-License-Identifier: GPL-3.0-or-later
"""The frenzy state a landed blow puts on (FUN_005d8c70: Frenzy and MonFrenzy), by game.exe's own code.

    export D2_MPQ_DIR=/path/to/d2
    uv run python frenzy_state.py --mutation-check
    uv run python frenzy_state.py inc > ../../tests/frenzy_state_cases.inc

A planted Skills row (nothing loaded from the MPQs): aurastate and auralencalc. The function runs whole. Hooked:
the unit's skill list and used skill (FUN_00620250, FUN_006444a0), the length calc (FUN_00646ca0), the state's stat
list, one list held in Python (find FUN_006256b0, make FUN_006251f0, FUN_006252d0, FUN_00625ce0, attach
FUN_00626e10, set FUN_00627150, get FUN_00625d00, expiry FUN_006260b0), the state bit (FUN_00639db0, FUN_00639e30),
the event filed (FUN_005417d0) and the aurastats' put (FUN_005c6cc0: the level asked).

A case line is `level length charges`, charges the count on the state before the blow, -1 with no state; then what
game.exe left: `charges frames level_asked`, frames from the game frame to the list's expiry.

Not covered: what the hooked functions do, the expiry callback (FUN_0056e900), a length not over 0.
"""
# gaps-runs: 005d8c70
import random
import sys

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EIP

import emu

PUT = 0x5D8C70
ROW = 0x23C
STATE, FRAME, LIST_STAT = 0x3A, 7000, 0xA9
MUTANTS = {
    "no_cap": (0x5D8DCD, "894df88bc1", "9090909090"),                 # keep the count past the level
    "counts_by_two": (0x5D8DC3, "83c001", "83c002"),
    "length_without_frame": (0x5D8CFF, "0381a8000000", "909090909090"),
    "new_list_starts_at_one": (0x5D8D5D, "6a006a00", "6a006a01"),
}


def need(cond, what):
    """Stop the run on something the reading doesn't expect."""
    if not cond:
        raise SystemExit(f"frenzy_state: {what}")


class Game:
    """game.exe with a planted Skills row and the state's stat list held here."""

    def __init__(self):
        """Plant the tables and the hooks."""
        e = self.e = emu.Emu()
        tables = e.alloc(0x1000)
        e.w32(0x744304, tables)
        self.row = e.alloc(ROW)
        e.w32(tables + 0xB98, self.row)
        e.w32(tables + 0xBA0, 1)
        e.w32(tables + 0xC4, 0x100)                                    # states
        self.game, self.unit, self.list = (e.alloc(0x200) for _ in range(3))
        self.now = {}

        def calc(e):
            """FUN_00646ca0(unit, calc, skill, level): auralencalc (+0x60)."""
            need((e.arg(0), e.arg(1), e.arg(2), e.arg(3)) == (self.unit, 0x1001, 0, self.now["level"]), "calc args")
            return self.now["length"]

        def find(e):
            """FUN_006256b0(unit, state)."""
            need((e.arg(0), e.arg(1)) == (self.unit, STATE), "find args")
            return self.list if self.now["charges"] is not None else 0

        def make(e):
            """FUN_006251f0: a new list, no stat set."""
            need(e.arg(1) == 2, "make args")
            self.now["charges"] = 0
            return self.list

        def set_stat(e):
            """FUN_00627150(list, stat, value, param)."""
            need((e.arg(0), e.arg(1), e.arg(3)) == (self.list, LIST_STAT, 0), "set args")
            self.now["charges"] = e.arg(2)
            return 0

        def get_stat(e):
            """FUN_00625d00(list, stat, param)."""
            need((e.arg(0), e.arg(1), e.arg(2)) == (self.list, LIST_STAT, 0), "get args")
            return self.now["charges"]

        def expiry(e):
            """FUN_006260b0(list, frame)."""
            need(e.arg(0) == self.list, "expiry args")
            self.now["expiry"] = e.arg(1)
            return 0

        def event(e):
            """FUN_005417d0(ECX game, EDX unit; 0xc, frame, 0, 0)."""
            need((e.mu.reg_read(UC_X86_REG_ECX), e.mu.reg_read(UC_X86_REG_EDX)) == (self.game, self.unit), "event regs")
            need((e.arg(0), e.arg(1)) == (0xC, self.now["expiry"]), "event args")
            return 0

        def stats(e):
            """FUN_005c6cc0(ECX unit, EDX list; row, skill, level): the aurastats at a level."""
            need((e.arg(0), e.arg(1)) == (self.row, 0), "aurastat args")
            self.now["asked"] = e.arg(2)
            return 0

        e.hook(0x620250, lambda e: self.list, 1)
        e.hook(0x6444A0, lambda e: 1, 1)
        e.hook(0x646CA0, calc, 4)
        e.hook(0x6256B0, find, 2)
        e.hook(0x6251F0, make, 5)
        e.hook(0x6252D0, lambda e: 0, 2)
        e.hook(0x625CE0, lambda e: 0, 2)
        e.hook(0x626E10, lambda e: 0, 3)
        e.hook(0x627150, set_stat, 4)
        e.hook(0x625D00, get_stat, 3)
        e.hook(0x6260B0, expiry, 2)
        e.hook(0x639DB0, lambda e: 0, 3)
        e.hook(0x639E30, lambda e: 0, 3)
        e.hook(0x5417D0, event, 4)
        e.hook(0x5C6CC0, stats, 3)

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

    def blow(self, case):
        """One landed blow: (charges after, frames to the expiry, level the aurastats were asked at)."""
        level, length, charges = case
        e, row = self.e, self.row
        e.mu.mem_write(row, bytes(ROW))
        e.w32(row + 0x60, 0x1001)                                     # auralencalc, looked up by its "pointer"
        e.mu.mem_write(row + 0x80, STATE.to_bytes(2, "little"))
        e.w32(self.game + 0xA8, FRAME)
        self.now = {"level": level, "length": length, "charges": None if charges < 0 else charges, "expiry": None, "asked": None}
        done = e.call(PUT, 0, level, ecx=self.game, edx=self.unit, limit=100_000)
        need(e.mu.reg_read(UC_X86_REG_EIP) == emu.RET_MAGIC and done == 1, "the put did not return 1")
        return self.now["charges"], self.now["expiry"] - FRAME, self.now["asked"]


def model(case):
    """The reading: one more charge, no more than the level."""
    level, length, charges = case
    after = min(max(charges, 0) + 1, level)
    return after, length, after


def cases(count, seed):
    """(level, length, charges): every small level and count, then random."""
    out = [(level, 250, charges) for level in (1, 2, 3, 5) for charges in range(-1, 8)]
    out += [(1, 1, -1), (20, 100000, 19), (20, 25, 20), (60, 500, 59)]
    rand = random.Random(seed)
    while len(out) < count:
        out.append((rand.randrange(1, 61), rand.randrange(1, 5000), rand.randrange(-1, 70)))
    return out


def main():
    """Check the reading, then its mutants; or print the test's cases."""
    game = Game()
    if "inc" in sys.argv[1:]:
        print("// Stock game.exe 1.14d, FUN_005d8c70 (the frenzy state); generated by tools/emu/frenzy_state.py.")
        print("// level, auralencalc, charges before (-1 no state), then charges, frames, aurastat level")
        for case in cases(120, 20261231):
            print("    { " + ", ".join(str(v) for v in case + game.blow(case)) + " },")
        return
    all_cases = cases(2000, 1)
    differ = sum(game.blow(case) != model(case) for case in all_cases)
    need(differ == 0, f"{differ} of {len(all_cases)} cases differ")
    print(f"ok: {len(all_cases)} FUN_005d8c70 blows as the reading says")
    if "--mutation-check" in sys.argv[1:]:
        for mutant in MUTANTS:
            undo = game.patch(mutant)
            caught = sum(game.blow(case) != model(case) for case in all_cases)
            undo()
            need(caught > 0, f"mutant {mutant} not caught")
            print(f"ok: mutant {mutant} caught ({caught} cases)")


if __name__ == "__main__":
    main()
