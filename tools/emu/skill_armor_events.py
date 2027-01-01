# SPDX-License-Identifier: GPL-3.0-or-later
"""Chilling Armor's answer to a ReturnFire missile by game.exe's own code (its event, FUN_005cab40).

    uv run python skill_armor_events.py gen N SEED > cases.txt
    uv run python skill_armor_events.py game cases.txt > g.txt
    ../../build/tests/test_skill_armor_events --cases cases.txt | diff g.txt -
    uv run python skill_armor_events.py inc 60 1 > ../../tests/skill_armor_events_cases.inc
    uv run python skill_armor_events.py --mutation-check

A case line is `merc level row wx wy sx sy owner`: the wearer is the hireling (1) or the player, the skill level,
whether the skill has a srvmissilea, the wearer's and the shooter's subtiles, whether the missile's owner is still
there. `game` prints the missile made (its row, level and target subtile), or `-`.

The event runs as in the exe, with FUN_0045c4b0 (the skill's row).
Hooked (not the claim): the missile's owner (FUN_00552fd0), the hostility test (FUN_00554200, always hostile here),
the fired missile's row (FUN_0046ace0, always one with ReturnFire: d2d keeps only those upstream), the owner's
position (FUN_0045adf0 / FUN_0045ae20) and the missile make (FUN_0059fa30, its record read).
"""
import random

import _skill_dos_rig as rig

# gaps-runs: 005cab40 0045c4b0

EVENT, SKILL, BOLT = 0x5CAB40, 40, 7


def gen(count, seed):
    """Write `count` random cases from `seed`."""
    rng = random.Random(seed)
    for _ in range(count):
        wx, wy = rng.randint(50, 100), rng.randint(50, 100)
        sx, sy = wx + rng.choice((-1, 1)) * rng.randint(1, 20), wy + rng.randint(-20, 20)
        print(rng.randint(0, 1), rng.randint(1, 99), int(rng.random() < 0.85), wx, wy, sx, sy, int(rng.random() < 0.85))


class Game(rig.Rig):
    """game.exe with what the event calls outside the claim hooked."""
    def __init__(self):
        """Plant the hooks."""
        super().__init__()
        e = self.e
        self.wearer, self.missile, self.owner = e.alloc(0x200), e.alloc(0x200), e.alloc(0x200)
        self.fired = e.alloc(0x20)
        self.byte(self.fired + 5, 0xFF)
        self.there, self.spot, self.made = 1, (0, 0), "-"
        e.hook(0x552FD0, lambda h: self.owner if self.there else 0, 0)
        e.hook(0x554200, lambda h: 1, 1)
        e.hook(0x46ACE0, lambda h: self.fired, 0)
        e.hook(0x45ADF0, lambda h: self.spot[0], 0)
        e.hook(0x45AE20, lambda h: self.spot[1], 0)
        e.hook(0x59FA30, self.make, 0)

    def make(self, h):
        """The missile make: read its row, level and target."""
        record = self.reg("edx")
        self.made = f"{h.r32(record + 0x10)} {h.r32(record + 0x30)} {h.s32(record + 0x1C)} {h.s32(record + 0x20)}"
        return 1

    def run(self, words):
        """Run one case and return its line."""
        _, level, has_row, _, _, sx, sy, there = map(int, words)
        self.word(self.row(SKILL) + 0x48, BOLT if has_row else -1)
        self.there, self.spot, self.made = there, (sx, sy), "-"
        self.e.call(EVENT, self.wearer, self.missile, 0, SKILL, level, ecx=0x1000, edx=0)
        return self.made


MUTANTS = (
    ("the armor answers a missile without an owner", 0x5CAB6D, b"\x0f\x84\xbe\x00\x00\x00", b"\x90" * 6),
    ("the bolt from the next missile column", 0x5CAB9B, b"\x0f\xbf\x78\x48", b"\x0f\xbf\x78\x4a"),
    ("the skill's id as the bolt's level", 0x5CABEB, b"\x89\x4d\xd0", b"\x89\x45\xd0"),
)

if __name__ == "__main__":
    rig.main(__doc__, "skill_armor_events.py", gen, Game, MUTANTS)
