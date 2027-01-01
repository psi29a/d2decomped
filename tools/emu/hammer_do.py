# SPDX-License-Identifier: GPL-3.0-or-later
"""Blessed Hammer's do (FUN_005d0040): the missile it asks for and Concentration's scaling, by game.exe's own code.

    export D2_MPQ_DIR=/path/to/d2
    uv run python hammer_do.py --mutation-check
    uv run python hammer_do.py inc > ../../tests/hammer_do_cases.inc

The do and its multiply-divide (FUN_00483360) run whole, on a planted tables block (the row is only tested to
exist). Hooked: the missile id (FUN_005d3cf0), the target point (FUN_0056d2c0), the missile's creation
(FUN_0059fa30: its parameter block is read there), its path (FUN_00648cf0, FUN_00649970), the influence
(FUN_006461d0; tools/emu/hammer_hit.py runs it) and the missile's stats 0x34 / 0x35 (FUN_006253b0, FUN_00627260).

A case line is `influence min max`, the missile's magic min / max (256ths) as made, then what the do left in them.

Not covered: what the hooked functions do.
"""
# gaps-runs: 005d0040 00483360
import random
import sys

from unicorn.x86_const import UC_X86_REG_EDX, UC_X86_REG_EIP

import emu

DO = 0x5D0040
MIN_STAT, MAX_STAT = 0x34, 0x35
SKILL, MISSILE_ID, PATH_TYPE = 0, 92, 0xE
MUTANTS = {
    "percent_of_percent": (0x5D012A, "8d7864", "8d7800"),             # lea edi, [eax + 100] -> [eax]
    "max_left_alone": (0x5D015E, "6a35", "6a36"),                     # writes the max under another stat
    "no_path_type": (0x5D0101, "6a0e", "6a0d"),
    "not_marked_a_cast": (0x5D00A6, "838fc400000040", "90909090909090"),
}


def need(cond, what):
    """Stop the run on something the reading doesn't expect."""
    if not cond:
        raise SystemExit(f"hammer_do: {what}")


def signed(value):
    """A 32-bit word as an int."""
    return value - (1 << 32) if value & 0x80000000 else value


class Game:
    """game.exe with the do's callees hooked."""

    def __init__(self):
        """Plant the tables and the hooks."""
        e = self.e = emu.Emu()
        tables = e.alloc(0x1000)
        e.w32(0x744304, tables)
        e.w32(tables + 0xB98, e.alloc(0x23C))
        e.w32(tables + 0xBA0, 1)
        self.game, self.unit, self.missile, self.path = (e.alloc(0x200) for _ in range(4))
        e.w32(self.missile + 0x2C, self.path)
        self.now = {}

        def point(e):
            """FUN_0056d2c0(ECX game, EDX unit; &x, &y)."""
            e.w32(e.arg(0), 100)
            e.w32(e.arg(1), 200)
            return 1

        def create(e):
            """FUN_0059fa30(ECX game, EDX params)."""
            params = e.mu.reg_read(UC_X86_REG_EDX)
            word = lambda offset: e.r32(params + offset)
            self.now["made"] = (word(0), word(4), word(8), word(0x10), word(0x20), word(0x1C), word(0x2C), word(0x30))
            return self.missile

        def influence(e):
            """FUN_006461d0(unit, skill)."""
            need((e.arg(0), e.arg(1)) == (self.unit, SKILL), "influence args")
            return self.now["influence"] & 0xFFFFFFFF

        def get_stat(e):
            """FUN_006253b0(missile, stat, param)."""
            need((e.arg(0), e.arg(2)) == (self.missile, 0), "get args")
            return self.now["stats"][e.arg(1)]

        def set_stat(e):
            """FUN_00627260(missile, stat, value, param)."""
            need((e.arg(0), e.arg(3)) == (self.missile, 0), "set args")
            self.now["stats"][e.arg(1)] = e.arg(2)
            return 0

        def path_type(e):
            """FUN_00648cf0(path, type)."""
            need(e.arg(0) == self.path, "path args")
            self.now["path"] = e.arg(1)
            return 0

        def path_find(e):
            """FUN_00649970(path, missile, 0)."""
            need((e.arg(0), e.arg(1), e.arg(2)) == (self.path, self.missile, 0), "route args")
            return 0

        e.hook(0x5D3CF0, lambda e: MISSILE_ID, 0)
        e.hook(0x56D2C0, point, 2)
        e.hook(0x59FA30, create, 0)
        e.hook(0x648CF0, path_type, 2)
        e.hook(0x649970, path_find, 3)
        e.hook(0x6461D0, influence, 2)
        e.hook(0x6253B0, get_stat, 3)
        e.hook(0x627260, set_stat, 4)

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

    def cast(self, case):
        """One do: (min, max, the missile asked for, path type, the unit's flags)."""
        percent, low, high = case
        e = self.e
        e.mu.mem_write(self.unit, bytes(0x200))
        self.now = {"influence": percent, "stats": {MIN_STAT: low, MAX_STAT: high, 0x36: 0}, "made": None, "path": None}
        done = e.call(DO, SKILL, 7, ecx=self.game, edx=self.unit, limit=100_000)
        need(e.mu.reg_read(UC_X86_REG_EIP) == emu.RET_MAGIC and done == 1, "the do did not return 1")
        return (signed(self.now["stats"][MIN_STAT]), signed(self.now["stats"][MAX_STAT]), self.now["made"],
                self.now["path"], e.r32(self.unit + 0xC4))


def quotient(value, over):
    """C's division: toward zero."""
    return abs(value) // over * (1 if value >= 0 else -1)


def model(game, case):
    """The reading: each scaled by 100 + influence percent over 100 (MulDiv), when the influence isn't 0."""
    percent, low, high = case

    def scaled(value):
        times = 100 + percent
        if value > 0x100000 and 100 <= value >> 4:                  # a big value divides first
            return signed((quotient(value, 100) * times) & 0xFFFFFFFF)
        if value > 0x100000:
            return quotient(value * times, 100)
        return quotient(signed((value * times) & 0xFFFFFFFF), 100)  # else the product in 32 bits

    if percent:
        low, high = scaled(low), scaled(high)
    made = (0x20, game.unit, game.unit, MISSILE_ID, 200, 100, SKILL, 7)    # y +0x20, x +0x1c, skill, level
    return low, high, made, PATH_TYPE, 0x40


def cases(count, seed):
    """(influence, min, max): the edges, then random."""
    out = [(p, 1000, 3000) for p in (0, 1, -1, 37, -99, -100, -150, 100, 262)]
    out += [(0, 0, 0), (50, 1, 3), (-50, 1, 3), (50, 0, 0)]
    out += [(37, 0x100000, 0x100001), (262, 0x3FFFFF, 0x400000)]      # both sides of MulDiv's divide-first branch
    rand = random.Random(seed)
    while len(out) < count:
        low = rand.randrange(0, 1 << 20)
        high = low + rand.randrange(0, 1 << 20)
        out.append((rand.randrange(-90, 700), low, high))
    return out


def differing(game, list_):
    """How many cases game.exe and the model answer differently."""
    return sum(game.cast(case) != model(game, case) for case in list_)


def main():
    """Check the reading, then its mutants; or print the test's cases."""
    game = Game()
    if "inc" in sys.argv[1:]:
        print("// Stock game.exe 1.14d, FUN_005d0040 (Blessed Hammer's do); generated by tools/emu/hammer_do.py.")
        print("// influence, min, max as made, then min, max as left")
        for case in cases(100, 20261231):
            print("    { " + ", ".join(str(v) for v in case + game.cast(case)[:2]) + " },")
        return
    all_cases = cases(3000, 1)
    differ = differing(game, all_cases)
    need(differ == 0, f"{differ} of {len(all_cases)} cases differ")
    print(f"ok: {len(all_cases)} FUN_005d0040 casts as the reading says")
    if "--mutation-check" in sys.argv[1:]:
        for mutant in MUTANTS:
            undo = game.patch(mutant)
            caught = differing(game, all_cases)
            undo()
            need(caught > 0, f"mutant {mutant} not caught")
            print(f"ok: mutant {mutant} caught ({caught} cases)")


if __name__ == "__main__":
    main()
