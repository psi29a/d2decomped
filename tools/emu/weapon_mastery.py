# SPDX-License-Identifier: GPL-3.0-or-later
"""The weapon mastery a fighter takes (FUN_00645830 with the throw masteries' FUN_00645720), by game.exe's own code.

    uv run python weapon_mastery.py --mutation-check
    uv run python weapon_mastery.py inc > ../../tests/weapon_mastery_cases.inc

A made-up item-type tree (nothing loaded from the MPQs) and a planted skill node: FUN_00645830 and FUN_00645720 run
whole. Hooked: the skill in use (FUN_00620250), the weapon's throwable test (FUN_0062ba80), the skill's itypea1
against type 0x30 `thro` (FUN_00629b50), the weapon against a mastery's type (FUN_00629bb0) and the unit's stat
entries (FUN_006261d0: { param, value } for stats 342..347).

A case line is `throwable weapon range itypea1`, then six `{ stat, type, value }` (stat 0 unused), then the answer
for kind 0 (to-hit), 1 (damage) and 2 (critical). weapon, itypea1 and type index TYPES; range is Skills.txt's
(1 h2h, 2 rng, 3 both), itypea1 -1 none.
"""
# gaps-runs: 00645830 00645720
import random
import struct
import sys

from unicorn.x86_const import UC_X86_REG_EIP

import emu

MASTERY = 0x645830
TYPES = ("weap", "thro", "swor", "spea", "jave", "knif", "tkni")
PARENTS = {"weap": (), "thro": ("weap",), "swor": ("weap",), "spea": ("weap",), "jave": ("thro", "spea"),
           "knif": ("weap",), "tkni": ("thro", "knif")}
WEAPONS = ("swor", "spea", "jave", "knif", "tkni")
THROWN_TYPE = 0x30
ENTRIES, MELEE, THROWN = 6, 342, 345
MUTANTS = {
    "h2h_range_throws_too": (0x645799, "0f8583000000", "909090909090"),
    "smallest_wins": (0x6458EF, "7e02", "7d02"),
    "throw_damage_reads_to_hit": (0x6457B8, "b85a010000", "b859010000"),
    "no_entry_type_test": (0x6458E4, "740d", "9090"),
}


def need(cond, what):
    """Stop the run on something the reading doesn't expect."""
    if not cond:
        raise SystemExit(f"weapon_mastery: {what}")


def is_type(kind, want):
    """Whether the made-up type `kind` is `want` or below it."""
    return kind == want or any(is_type(parent, want) for parent in PARENTS[kind])


class Game:
    """game.exe with a planted skill node and the unit's stats held here."""

    def __init__(self):
        """Plant the node and the hooks."""
        e = self.e = emu.Emu()
        self.unit, self.weapon, self.node, self.record = (e.alloc(0x100) for _ in range(4))
        self.now = {}

        def type_of_weapon(e):
            """FUN_00629bb0(weapon, type index)."""
            need(e.arg(0) == self.weapon, "weapon type's item")
            return int(is_type(self.now["weapon"], TYPES[e.arg(1)]))

        def skill_type(e):
            """FUN_00629b50(type, 0x30): the skill's itypea1 (a type index + 1 here) against thro."""
            need(e.arg(1) == THROWN_TYPE, "itypea1's test")
            return int(is_type(TYPES[e.arg(0) - 1], "thro"))

        def entries(e):
            """FUN_006261d0(unit, stat, buffer, 32): the unit's entries of one stat."""
            need((e.arg(0), e.arg(3)) == (self.unit, 0x20), "entries' args")
            found = [(kind, value) for stat, kind, value in self.now["entries"] if stat == e.arg(1)]
            for at, (kind, value) in enumerate(found):
                e.mu.mem_write(e.arg(2) + at * 8, struct.pack("<HHi", kind, 0, value))
            return len(found)

        e.hook(0x620250, lambda e: self.node, 1)
        e.hook(0x62BA80, lambda e: self.now["throwable"], 1)
        e.hook(0x629B50, skill_type, 2)
        e.hook(0x629BB0, type_of_weapon, 2)
        e.hook(0x6261D0, entries, 4)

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

    def mastery(self, case):
        """game.exe's answers for kinds 0, 1 and 2."""
        throwable, weapon, range_, itype, found = case
        e = self.e
        self.now = {"throwable": throwable, "weapon": TYPES[weapon],
                    "entries": [(stat, kind, value) for stat, kind, value in found]}
        e.mu.mem_write(self.record + 0x14, bytes([range_]))
        e.mu.mem_write(self.record + 0x18, struct.pack("<h", itype + 1))
        e.w32(self.node, self.record)
        out = []
        for kind in range(3):
            value = e.call(MASTERY, self.unit, self.weapon, 0, kind, limit=100_000)
            need(e.mu.reg_read(UC_X86_REG_EIP) == emu.RET_MAGIC, "the call did not return")
            out.append(value - (1 << 32) if value >> 31 else value)
        return tuple(out)


def model(case):
    """The reading: a throwable thrown by a ranged `thro` skill takes 345..347, else 342..344; the best that fits."""
    throwable, weapon, range_, itype, found = case
    first = THROWN if throwable and range_ == 2 and itype >= 0 and is_type(TYPES[itype], "thro") else MELEE
    return tuple(max([value for stat, kind, value in found
                      if stat == first + which and is_type(TYPES[weapon], TYPES[kind])] + [0]) for which in range(3))


def cases(count, seed):
    """Random weapons, skills and masteries, one entry per (stat, type)."""
    rand = random.Random(seed)
    out = []
    while len(out) < count:
        weapon = TYPES.index(rand.choice(WEAPONS))
        found = {}
        for _ in range(rand.randrange(ENTRIES + 1)):
            found[(rand.randrange(MELEE, THROWN + 3), rand.randrange(len(TYPES)))] = rand.choice((1, 5, 20, 40, 0, -3))
        out.append((int(rand.random() < 0.7), weapon, rand.choice((1, 2, 2, 3)),
                    rand.choice((-1, TYPES.index("thro"), TYPES.index("jave"), TYPES.index("knif"), TYPES.index("weap"))),
                    [(stat, kind, value) for (stat, kind), value in found.items()]))
    return out


def main():
    """Check the reading, then its mutants; or print the test's cases."""
    game = Game()
    if "inc" in sys.argv[1:]:
        print("// Stock game.exe 1.14d, FUN_00645830 / FUN_00645720; generated by tools/emu/weapon_mastery.py.")
        print("// throwable, weapon, range, itypea1, six { stat, type, value }, then to-hit, damage, critical")
        for case in cases(300, 20261231):
            found = case[4] + [(0, 0, 0)] * (ENTRIES - len(case[4]))
            listed = ", ".join(f"{{ {s}, {k}, {v} }}" for s, k, v in found)
            head = ", ".join(str(v) for v in case[:4])
            answer = ", ".join(str(v) for v in game.mastery(case))
            print(f"    {{ {head}, {{{{ {listed} }}}}, {{ {answer} }} }},")
        return
    all_cases = cases(3000, 1)
    differ = sum(game.mastery(case) != model(case) for case in all_cases)
    need(differ == 0, f"{differ} of {len(all_cases)} cases differ")
    print(f"ok: {len(all_cases)} FUN_00645830 weapons as the reading says")
    if "--mutation-check" in sys.argv[1:]:
        for mutant in MUTANTS:
            undo = game.patch(mutant)
            caught = sum(game.mastery(case) != model(case) for case in all_cases)
            undo()
            need(caught > 0, f"mutant {mutant} not caught")
            print(f"ok: mutant {mutant} caught ({caught} cases)")


if __name__ == "__main__":
    main()
