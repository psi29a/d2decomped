# SPDX-License-Identifier: GPL-3.0-or-later
"""Three sorceress dos by game.exe's own code: a self state with events (srvdofunc 23, FUN_005c9c10: Blaze, Energy
Shield), Enchant (25, FUN_005ca030) and Chain Lightning's hops (26, FUN_005ca1b0).

    uv run python skill_state_dos.py gen N SEED > cases.txt
    uv run python skill_state_dos.py game cases.txt > g.txt
    ../../build/tests/test_skill_state_dos --cases cases.txt | diff g.txt -
    uv run python skill_state_dos.py inc 60 1 > ../../tests/skill_state_dos_cases.inc
    uv run python skill_state_dos.py --mutation-check

A case line is `s len` (auralen's value), `e len v1..v6` (auralen's and the six aurastat calcs' values) or `c calc1`.
`game` prints, for do 23, the state's length in frames and the stats 0x15e / 0x15f it keeps (skill, level); for
Enchant, who holds the state (`target` for an ally, `caster` else), its length and its `stat:value` pairs (a calc of 0
sets none; the `a` cases' target is an ally, the `e` cases' isn't); for Chain Lightning, the missile's hop count.

The three dos run as in the exe, on made-up rows.
Hooked (not the claim): the calcs (FUN_00646ca0), the state's put (FUN_0056e970, its record read), stat sets
(FUN_00627150), the aurastats (FUN_005c6dc0), the state's events (FUN_005c0b50, FUN_0056e740), the target
(FUN_00553540), the ally test (FUN_00554de0), the state bit (FUN_00639e30), the missile make (FUN_0056ecb0) and its
hop count (FUN_0064a710).
"""
import random

import _skill_dos_rig as rig

# gaps-runs: 005c9c10 005ca030 005ca1b0

SELF_STATE, ENCHANT, CHAIN, SKILL, LEVEL = 0x5C9C10, 0x5CA030, 0x5CA1B0, 53, 5
AURALEN, FIRST_STAT, CALC1 = 0x1000, 0x2000, 0x3000
STATS = (21, 22, 23, 24, 25, 26)


def gen(count, seed):
    """Write `count` random cases of each kind from `seed`."""
    rng = random.Random(seed)
    for _ in range(count):
        print("s", rng.randint(1, 20000))
        for kind in "ae":
            print(kind, rng.randint(1, 20000), *(rng.choice((0, rng.randint(1, 30000))) for _ in STATS))
        print("c", rng.randint(0, 40))


class Game(rig.Rig):
    """game.exe with what the three dos call outside the claim hooked."""
    def __init__(self):
        """Plant the rows and the hooks."""
        super().__init__()
        e = self.e
        row = self.row(SKILL)
        self.word(row + 0x48, 7)
        e.w32(row + 0x60, AURALEN)
        e.w32(row + 0x138, CALC1)
        for slot, stat in enumerate(STATS):
            self.word(row + 0x54 + 2 * slot, stat)
            e.w32(row + 0x68 + 4 * slot, FIRST_STAT + slot)
        self.word(row + 0x80, 30)
        for slot in range(3):
            self.word(row + 0x84 + 2 * slot, 0xFFFF)
        self.unit, self.target = e.alloc(0x200), e.alloc(0x200)
        self.calcs, self.ally, self.put, self.sets, self.hops = {}, 0, None, [], None
        e.hook(0x646CA0, lambda h: self.calcs[h.arg(1)], 4)
        e.hook(0x56E970, self.put_state, 0)
        e.hook(0x627150, self.set_stat, 4)
        e.hook(0x5C6DC0, lambda h: 0, 3)
        e.hook(0x5C0B50, lambda h: 0, 2)
        e.hook(0x56E740, lambda h: 0, 6)
        e.hook(0x553540, lambda h: self.target, 2)
        e.hook(0x554DE0, lambda h: self.ally, 1)
        e.hook(0x639E30, lambda h: 0, 3)
        e.hook(0x56ECB0, lambda h: 0x6000, 8)
        e.hook(0x64A710, self.set_hops, 2)

    def put_state(self, h):
        """The state's put: read the holder and the length from its record."""
        record = self.reg("ecx")
        self.put = ("target" if h.r32(record + 4) == self.target else "caster", h.r32(record + 0x10))
        return 0x5000

    def set_stat(self, h):
        """A stat set on the state's list."""
        self.sets.append((h.arg(1), h.arg(2)))
        return 0

    def set_hops(self, h):
        """The missile's hop count."""
        self.hops = h.arg(1)
        return 0

    def run(self, words):
        """Run one case and return its line."""
        kind, numbers = words[0], [int(word) for word in words[1:]]
        self.put, self.sets, self.hops = None, [], None
        do = {"s": SELF_STATE, "a": ENCHANT, "e": ENCHANT, "c": CHAIN}[kind]
        self.ally = int(kind == "a")
        if kind == "s":
            self.calcs = {AURALEN: numbers[0]}
        elif kind == "c":
            self.calcs = {CALC1: numbers[0]}
        else:
            self.calcs = {AURALEN: numbers[0], **{FIRST_STAT + slot: value for slot, value in enumerate(numbers[1:])}}
        self.e.call(do, SKILL, LEVEL, ecx=0x1000, edx=self.unit)
        if kind == "s":
            kept = dict(self.sets)
            return f"{self.put[1]} {kept[0x15E]} {kept[0x15F]}"
        if kind == "c":
            return str(self.hops)
        return " ".join([self.put[0], str(self.put[1])] + [f"{stat}:{value}" for stat, value in self.sets])


MUTANTS = (
    ("do 23 keeps the level as its skill", 0x5C9CF5, b"\x8b\x55\x08", b"\x8b\x55\x0c"),
    ("Enchant on a target that is no ally", 0x5CA0B9, b"\x89\x5d\xfc\x8b\xfb", b"\x90" * 5),
    ("Chain Lightning's hops from the missile row", 0x5CA235, b"\x8b\x4d\x0c", b"\x8b\x4d\x08"),
)

if __name__ == "__main__":
    rig.main(__doc__, "skill_state_dos.py", gen, Game, MUTANTS)
