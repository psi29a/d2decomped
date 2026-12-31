# SPDX-License-Identifier: GPL-3.0-or-later
"""The record Frenzy's blow (FUN_005d8b10) and Leap Attack's strike (FUN_005da660) build, by game.exe's own code.

    export D2_MPQ_DIR=/path/to/d2
    uv run python frenzy_record.py --mutation-check
    uv run python frenzy_record.py inc > ../../tests/frenzy_record_cases.inc

A planted Skills row (nothing loaded from the MPQs): ToHit / LevToHit, calc1 and calc4, EType, ResultFlags,
HitFlags, HitClass, SrcDam. FUN_006449f0 (the to-hit) runs for real and both functions run whole. Hooked: the roll
(FUN_0057ec10: hit or not, and the bonus it was given), the calcs (FUN_00646ca0: the value planted for the field the
caller read), the element (FUN_0056e0c0), the record's build (FUN_0057dbf0: the record and src damage are read there),
FUN_0057d4f0, FUN_00620c10, the skill node (FUN_00620250 none), Leap Attack's skill node (FUN_006439f0), its target
(FUN_005da490), the weapon's hit class (FUN_00623c20), the overlay (FUN_00621e40) and the stun list's lookup and
removal (FUN_006256b0, FUN_006277e0, FUN_00626cd0).

The percent is stored whenever EType isn't 0, the element only when it is above 0.

A case line is `leap level tohit levtohit calc1 calc4 etype result_flags hit_class hit`, then what game.exe made of a
hit: `bonus ed conv_etype conv_pct knockback record_hit_class srcdam` (conv_etype the game's ElemTypes id, 0 none).

Not covered: what the hooked functions do; Leap Attack's overlay row check.
"""
# gaps-runs: 005d8b10 005da660 006449f0
import random
import sys

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EIP

import emu

FRENZY, LEAP = 0x5D8B10, 0x5DA660
ROW = 0x23C
WEAPON_CLASS = 7
STUN = 0x15
MUTANTS = {
    "frenzy_drops_result_flags": (0x5D8B8F, "660bc6", "669090"),     # or ax, [esi+0x12e] -> or ax, si; see patch()
    "frenzy_ed_from_calc2": (0x5D8BB3, "8b9638010000", "8b963c010000"),
    "frenzy_conv_at_zero": (0x5D8BE5, "7e09", "7c09"),
    "frenzy_default_srcdam": (0x5D8C0C, "c6451080", "c6451040"),
    "leap_no_knockback": (0x5DA6F7, "66834d9408", "66834d9400"),
    "leap_ed_from_calc2": (0x5DA710, "8b8f38010000", "8b8f3c010000"),
    "leap_keeps_weapon_class_out": (0x5DA70A, "8945f0", "909090"),
}


def need(cond, what):
    """Stop the run on something the reading doesn't expect."""
    if not cond:
        raise SystemExit(f"frenzy_record: {what}")


class Game:
    """game.exe with a planted Skills row and the callees hooked."""

    def __init__(self):
        """Plant the tables and the hooks."""
        e = self.e = emu.Emu()
        tables = e.alloc(0x1000)
        e.w32(0x744304, tables)
        self.row = e.alloc(ROW)
        e.w32(tables + 0xB98, self.row)
        e.w32(tables + 0xBA0, 1)
        self.game, self.unit, self.target = (e.alloc(0x200) for _ in range(3))
        self.now = {}

        def regs():
            """ECX and EDX."""
            return e.mu.reg_read(UC_X86_REG_ECX), e.mu.reg_read(UC_X86_REG_EDX)

        def to_hit(e):
            """FUN_0057ec10(ECX game, EDX unit; target, bonus, 0)."""
            need(regs() == (self.game, self.unit) and (e.arg(0), e.arg(2)) == (self.target, 0), "to-hit args")
            self.now["bonus"] = e.arg(1)
            return self.now["hit"]

        def calc(e):
            """FUN_00646ca0(unit, calc, skill, level): the planted value of the field passed."""
            need((e.arg(0), e.arg(2), e.arg(3)) == (self.unit, 0, self.now["level"]), "calc args")
            return self.now["calcs"].get(e.arg(1), 0) & 0xFFFFFFFF

        def element(e):
            """FUN_0056e0c0: the skill's element."""
            need((e.arg(0), e.arg(1)) == (0, self.now["level"]), "element args")
            return 0

        def build(e):
            """FUN_0057dbf0(ECX game, EDX unit; target, record, src damage)."""
            need(regs() == (self.game, self.unit) and e.arg(0) == self.target, "build args")
            record = e.arg(1)
            self.now["record"] = (e.r32(record), e.r16(record + 4), e.r32(record + 0xC), e.r32(record + 0x60),
                                  e.read(record + 0x65, 1)[0], e.r32(record + 0x68), e.arg(2) & 0xFF)
            return 0

        def node(e):
            """FUN_006439f0: Leap Attack's skill node."""
            return self.target

        e.hook(0x620C10, lambda e: 0, 2)
        e.hook(0x57EC10, to_hit, 3)
        e.hook(0x646CA0, calc, 4)
        e.hook(0x56E0C0, element, 2)
        e.hook(0x57DBF0, build, 3)
        e.hook(0x57D4F0, lambda e: 0, 2)
        e.hook(0x620250, lambda e: 0, 1)
        e.hook(0x6439F0, node, 0)
        e.hook(0x5DA490, lambda e: self.target, 2)
        e.hook(0x623C20, lambda e: WEAPON_CLASS, 0)
        e.hook(0x621E40, lambda e: 0, 3)
        e.hook(0x6256B0, lambda e: 0, 2)
        e.hook(0x6277E0, lambda e: 0, 2)
        e.hook(0x626CD0, lambda e: 0, 1)

    def patch(self, mutant):
        """Change game.exe's bytes for a mutant; returns the undo."""
        addr, old, new = MUTANTS[mutant]
        old, new = bytes.fromhex(old), bytes.fromhex(new)
        if mutant == "frenzy_drops_result_flags":
            old, new = self.e.read(addr, 7), b"\x90" * 7             # or ax, [esi+0x12e]
            need(old == bytes.fromhex("660b862e010000"), "mutant site moved")
        need(self.e.read(addr, len(old)) == old, f"{mutant}: bytes at {addr:x} are {self.e.read(addr, len(old)).hex()}")
        self.e.mu.mem_write(addr, new)
        self.e.mu.ctl_remove_cache(addr, addr + len(new))
        return lambda: (self.e.mu.mem_write(addr, old), self.e.mu.ctl_remove_cache(addr, addr + len(old)))

    def strike(self, case):
        """One blow of the case's skill: (bonus, record) with record None when the roll missed."""
        leap, level, tohit, levtohit, calc1, calc4, etype, result, hit_class, hit = case
        e, row = self.e, self.row
        e.mu.mem_write(row, bytes(ROW))
        e.mu.mem_write(row + 0x4E, b"\xff\xff")                       # no overlay
        e.w32(row + 0x198, tohit)
        e.w32(row + 0x19C, levtohit)
        e.w32(row + 0x1A0, 0xFFFFFFFF)                                # no ToHitCalc
        e.mu.mem_write(row + 0x12E, result.to_bytes(2, "little"))
        e.w32(row + 0x134, hit_class)
        e.w32(row + 0x138, 0x1001)                                    # calc1's value is looked up by its "pointer"
        e.w32(row + 0x13C, 0x1002)
        e.w32(row + 0x144, 0x1004)
        e.mu.mem_write(row + 0x1DC, bytes([etype]))
        e.mu.mem_write(self.unit, bytes(0x200))
        e.view("unit", self.unit).type = 0
        self.now = {"level": level, "hit": hit, "record": None, "calcs": {0x1001: calc1, 0x1002: 999, 0x1004: calc4}}
        if leap:
            done = e.call(LEAP, self.game, 0, level, regs={"eax": self.unit}, limit=200_000)
        else:
            done = e.call(FRENZY, self.target, 0, level, ecx=self.game, edx=self.unit, limit=200_000)
        need(e.mu.reg_read(UC_X86_REG_EIP) == emu.RET_MAGIC and done == 1, f"the {'leap' if leap else 'frenzy'} blow did not return 1")
        return self.now["bonus"], self.now["record"]


def answer(game, case):
    """What game.exe made of a case: (bonus, ed, conv_etype, conv_pct, knockback, hit_class, srcdam), zeros on a miss."""
    bonus, record = game.strike(case)
    if record is None:
        return (bonus, 0, 0, 0, 0, 0, 0)
    _, result, ed, hit_class, conv_type, conv_pct, srcdam = record
    return (bonus, signed(ed), conv_type, signed(conv_pct), int(bool(result & 8)), hit_class, srcdam)


def signed(value):
    """A record word as the int game.exe reads it."""
    return value - (1 << 32) if value & 0x80000000 else value


def model(case):
    """The reading, written apart from game.exe's code."""
    leap, level, tohit, levtohit, calc1, calc4, etype, result, hit_class, hit = case
    bonus = 0 if level <= 0 else (tohit + levtohit * (level - 1)) & 0xFFFFFFFF
    if not hit & 1:
        return (bonus, 0, 0, 0, 0, 0, 0 if leap else 0x80)            # only Frenzy still builds the record
    conv = (etype if calc4 > 0 else 0, calc4 if etype else 0)        # the percent is stored before its test
    knockback = 1 if leap else int(bool((hit | result) & 8))
    return (bonus, calc1, conv[0], conv[1], knockback, WEAPON_CLASS if leap else hit_class, 0x80)


def cases(count, seed):
    """(leap, level, tohit, levtohit, calc1, calc4, etype, result_flags, hit_class, hit): edges, then random."""
    out = []
    for leap in (0, 1):
        for calc4 in (-5, 0, 1):
            for etype in (0, 1, 2, 3, 4, 5):
                out.append((leap, 5, 20, 3, 40, calc4, etype, 0, 0, 1))
        out += [(leap, 1, 50, 15, -60, 0, 0, 0, 0, 1), (leap, 0, 50, 15, 40, 0, 0, 0, 0, 1), (leap, 9, 100, 7, 80, 0, 0, 0, 0, 0)]
    out += [(0, 4, 10, 2, 30, 0, 0, 8, 0, 1), (0, 4, 10, 2, 30, 0, 0, 8, 0, 0), (0, 4, 10, 2, 30, 25, 3, 2, 5, 1)]
    rand = random.Random(seed)
    while len(out) < count:
        leap = rand.randrange(2)
        out.append((leap, rand.randrange(1, 61), rand.randrange(0, 200), rand.randrange(0, 40), rand.randrange(-100, 600),
                    rand.randrange(-20, 120), rand.choice((0, 1, 2, 3, 4, 5)), 0 if leap else rand.choice((0, 0, 8)),
                    0 if leap else rand.choice((0, 0, 3)), rand.choice((0, 1, 1, 1))))
    return out


def differing(game, list_):
    """How many cases game.exe and the model answer differently."""
    return sum(answer(game, case) != model(case) for case in list_)


def main():
    """Check the reading, then its mutants; or print the test's cases."""
    game = Game()
    if "inc" in sys.argv[1:]:
        print("// Stock game.exe 1.14d, FUN_005d8b10 (Frenzy) and FUN_005da660 (Leap Attack); tools/emu/frenzy_record.py.")
        print("// leap level tohit levtohit calc1 calc4 etype result_flags hit_class hit, then bonus ed conv_etype")
        print("// conv_pct knockback hit_class srcdam")
        for case in cases(200, 20261231):
            print("    { " + ", ".join(str(v) for v in case + answer(game, case)) + " },")
        return
    all_cases = cases(3000, 1)
    differ = differing(game, all_cases)
    need(differ == 0, f"{differ} of {len(all_cases)} cases differ")
    print(f"ok: {len(all_cases)} FUN_005d8b10 / FUN_005da660 blows as the reading says")
    if "--mutation-check" in sys.argv[1:]:
        for mutant in MUTANTS:
            undo = game.patch(mutant)
            caught = differing(game, all_cases)
            undo()
            need(caught > 0, f"mutant {mutant} not caught")
            print(f"ok: mutant {mutant} caught ({caught} cases)")


if __name__ == "__main__":
    main()
