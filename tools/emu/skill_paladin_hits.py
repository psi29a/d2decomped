# SPDX-License-Identifier: GPL-3.0-or-later
"""What the paladin's Smite (srvdofunc 150, FUN_005ce9f0, a player's branch) and Sacrifice's start (srvstfunc 29,
FUN_005ce790) put in the hit they build, by game.exe's own code.

    uv run python skill_paladin_hits.py gen N SEED > cases.txt
    uv run python skill_paladin_hits.py game cases.txt > g.txt
    ../../build/tests/test_skill_paladin_hits --cases cases.txt | diff g.txt -
    uv run python skill_paladin_hits.py inc 100 1 > ../../tests/skill_paladin_hits_cases.inc
    uv run python skill_paladin_hits.py --mutation-check

A case line is `s min max holy hmin hmax others calc1 calc2 flags` (the shield's damage, Holy
Shield's state or not and its skill's damage, other self states cast before (1), after (2) or around (3) it, which
game.exe never reads, then Smite's calc1, calc2 and ResultFlags) or `c bonus calc1 srcdam flags` (Sacrifice's to-hit,
calc1, SrcDam and ResultFlags, on a target in reach that the roll hits). `game` prints, for Smite, `min max ed stun
knock` (the damage in 256ths handed to FUN_0057b420, calc1 %, calc2 frames, ResultFlags' bit 8);
for Sacrifice, `bonus ed srcdam knock`.

FUN_005ce9f0 and FUN_005ce790 run as in the exe, on made-up rows.
Hooked (not the claim): the target (FUN_00553540), the reach (FUN_00622c40), the unit's skill (FUN_00620250), the
shield and its items.txt record (FUN_0063c8f0, FUN_006335f0), state 0x65 and its list, skill and level (FUN_00639df0,
FUN_006256b0, FUN_006260e0, FUN_00626100), that skill's damage (FUN_00647bc0 / FUN_00647d00), the calcs
(FUN_00646ca0), the to-hit (FUN_006449f0), the roll (FUN_0057ec10), the record's build, element, store and apply
(FUN_0057b420, FUN_0056e0c0, FUN_0057dbf0, FUN_0057d4f0).
"""
import random

import _skill_dos_rig as rig

# gaps-runs: 005ce9f0 005ce790

SMITE, SACRIFICE_START, SMITE_SKILL, SACRIFICE_SKILL = 0x5CE9F0, 0x5CE790, 97, 96
CALC1, CALC2, HOLY_SHIELD = 0x1111, 0x2222, 0x65


def gen(count, seed):
    """Write `count` random cases of each kind from `seed`."""
    rng = random.Random(seed)
    for _ in range(count):
        low, hs_low = rng.randint(1, 60), rng.randint(1, 80)
        print("s", low, low + rng.randint(0, 60), int(rng.random() < 0.7), hs_low,
              hs_low + rng.randint(0, 80), rng.randrange(4), rng.randint(0, 300), rng.randint(0, 60),
              rng.choice((8, 8, 0, 9)))
        print("c", rng.randint(0, 200), rng.randint(0, 400), rng.choice((128, 64, 0)), rng.choice((0, 8)))


class Game(rig.Rig):
    """game.exe with what the two call outside the claim hooked."""
    def __init__(self):
        """Plant the rows and the hooks."""
        super().__init__()
        e = self.e
        for skill in (SMITE_SKILL, SACRIFICE_SKILL):
            e.w32(self.row(skill) + 0x138, CALC1)
            e.w32(self.row(skill) + 0x13C, CALC2)
        self.unit, self.target, self.item, self.record = e.alloc(0x200), e.alloc(0x200), e.alloc(0x40), e.alloc(0x200)
        self.case, self.built, self.stored, self.bonus = {}, None, None, 0
        e.hook(0x553540, lambda h: self.target, 2)
        e.hook(0x622C40, lambda h: 1, 3)
        e.hook(0x620250, lambda h: 0x3000, 1)
        e.hook(0x63C8F0, self.shield, 2)
        e.hook(0x6335F0, lambda h: self.record, 1)
        e.hook(0x639DF0, lambda h: self.case["holy"] if h.arg(1) == HOLY_SHIELD else 0, 2)
        e.hook(0x6256B0, lambda h: 0x3000 if h.arg(1) == HOLY_SHIELD else 0, 2)
        e.hook(0x6260E0, lambda h: 117, 1)
        e.hook(0x626100, lambda h: 5, 1)
        e.hook(0x647BC0, lambda h: self.case["hs_low"] << 8, 4)
        e.hook(0x647D00, lambda h: self.case["hs_high"] << 8, 4)
        e.hook(0x646CA0, lambda h: self.case["calc"][h.arg(1)], 4)
        e.hook(0x6449F0, lambda h: self.case["bonus"], 4)
        e.hook(0x57EC10, self.roll, 3)
        e.hook(0x57B420, self.build, 6)
        e.hook(0x56E0C0, lambda h: 0, 2)
        e.hook(0x57DBF0, self.store, 3)
        e.hook(0x57D4F0, lambda h: 0, 2)

    def shield(self, h):
        """The shield's lookup: hand back the item."""
        h.w32(h.arg(1), self.item)
        return 1

    def roll(self, h):
        """The to-hit roll: keep its bonus; Smite's misses (the do hits all the same), Sacrifice's hits."""
        self.bonus = h.arg(1)
        return self.case["roll"]

    def build(self, h):
        """The physical part's build: keep the damage, the percent and the SrcDam it was handed."""
        self.built = (h.arg(1), h.arg(2), h.arg(3), h.arg(5))
        return 0

    def store(self, h):
        """The record's store: keep its result flags and stun length."""
        at = h.arg(1)
        self.stored = (h.r16(at + 4), h.r32(at + 0x44))
        return 0

    def run(self, words):
        """Run one case and return its line."""
        kind, numbers = words[0], [int(word) for word in words[1:]]
        e = self.e
        self.built = self.stored = None
        e.w32(self.unit, 0)
        if kind == "s":
            low, high, holy, hs_low, hs_high, _, calc1, calc2, flags = numbers
            self.case = {"holy": holy, "hs_low": hs_low, "hs_high": hs_high, "roll": 0,
                         "calc": {CALC1: calc1, CALC2: calc2}}
            self.byte(self.record + 0xFE, low)
            self.byte(self.record + 0xFF, high)
            self.word(self.row(SMITE_SKILL) + 0x12E, flags)
            e.call(SMITE, SMITE_SKILL, 5, ecx=0x1000, edx=self.unit)
            return " ".join(map(str, self.built[:3] + (self.stored[1], int(bool(self.stored[0] & 8)))))
        bonus, calc1, srcdam, flags = numbers
        self.case = {"bonus": bonus, "roll": 1, "calc": {CALC1: calc1, CALC2: 0}}
        self.byte(self.row(SACRIFICE_SKILL) + 0x1A5, srcdam)
        self.word(self.row(SACRIFICE_SKILL) + 0x12E, flags)
        e.call(SACRIFICE_START, SACRIFICE_SKILL, 5, ecx=0x1000, edx=self.unit)
        return " ".join(map(str, (self.bonus, self.built[2], self.built[3], int(bool(self.stored[0] & 8)))))


MUTANTS = (
    ("Smite's Holy Shield minimum left out", 0x5CEAF4, b"\x01\x45\xfc", b"\x90" * 3),
    ("Smite's stun from calc1", 0x5CEB3D, b"\x8b\x97\x3c\x01\x00\x00", b"\x8b\x97\x38\x01\x00\x00"),
    ("Sacrifice's SrcDam from the next byte", 0x5CE83F, b"\x0f\xb6\x8e\xa5\x01\x00\x00", b"\x0f\xb6\x8e\xa6\x01\x00\x00"),
)

if __name__ == "__main__":
    rig.main(__doc__, "skill_paladin_hits.py", gen, Game, MUTANTS)
