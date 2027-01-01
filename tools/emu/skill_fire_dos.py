# SPDX-License-Identifier: GPL-3.0-or-later
"""The sorceress's two ground fires by game.exe's own code: Blaze's per-step do (FUN_005c9d90) and Fire Wall's
(srvdofunc 24, FUN_005c9ea0).

    uv run python skill_fire_dos.py gen N SEED > cases.txt
    uv run python skill_fire_dos.py game cases.txt > g.txt
    ../../build/tests/test_skill_fire_dos --cases cases.txt | diff g.txt -
    uv run python skill_fire_dos.py inc 200 1 > ../../tests/skill_fire_dos_cases.inc
    uv run python skill_fire_dos.py --mutation-check

A case line is `b state moved town level x y` (a unit under state blaze or not, whose path entered a new subtile or
not, its room a town's or not, the state's level, its subtile) or `w cx cy px py unit tx ty town` (the caster's
subtile, the path's point, a target unit or none and its subtile, the point's room a town's or not). `game` prints
the missiles made, `row x y target_x target_y` each, `-` none. Row 10 is srvmissilea, 11 srvmissileb.

FUN_005c9d90, FUN_005c9ea0 and the Skills row getter FUN_0045c4b0 run as in the exe, on made-up rows.
Hooked (not the claim): the path's new-subtile flag (FUN_006505c0), the state's stat list and its stats
(FUN_006256b0, FUN_00625d00), the room getters (FUN_00620bb0, FUN_00463740) and the town test (FUN_0061ab00), the
positions (FUN_0045adf0 / FUN_0045ae20, FUN_00648a00 / FUN_00648a10), the missile's fit test (FUN_0056e450), the
target (FUN_00553540) and the missile make (FUN_0059fa30, its record read).
"""
import random

import _skill_dos_rig as rig

# gaps-runs: 005c9d90 005c9ea0 0045c4b0

BLAZE_DO, WALL_DO, SKILL, ROW_A, ROW_B = 0x5C9D90, 0x5C9EA0, 46, 10, 11


def gen(count, seed):
    """Write `count` random cases of each kind from `seed`."""
    rng = random.Random(seed)
    for _ in range(count):
        x, y = rng.randint(100, 400), rng.randint(100, 400)
        print("b", int(rng.random() < 0.85), int(rng.random() < 0.8), int(rng.random() < 0.25), rng.randint(1, 30), x, y)
        px, py = x + rng.choice((0, rng.randint(-30, 30))), y + rng.choice((0, rng.randint(-30, 30)))
        unit = int(rng.random() < 0.5)
        tx, ty = x + rng.randint(-30, 30), y + rng.randint(-30, 30)
        print("w", x, y, px, py, unit, tx, ty, 0)


class Game(rig.Rig):
    """game.exe with what the two dos call outside the claim hooked."""
    def __init__(self):
        """Plant the rows and the hooks."""
        super().__init__()
        e = self.e
        self.word(self.row(SKILL) + 0x48, ROW_A)
        self.word(self.row(SKILL) + 0x4A, ROW_B)
        self.unit, self.target = e.alloc(0x200), e.alloc(0x200)
        e.w32(self.unit + 0x2C, e.alloc(0x40))
        self.case, self.made = {}, []
        e.hook(0x6505C0, lambda h: self.case["moved"], 1)
        e.hook(0x6256B0, lambda h: 0x3000 if self.case["state"] else 0, 2)
        e.hook(0x625D00, lambda h: {0x15E: SKILL, 0x15F: self.case["level"]}[h.arg(1)], 3)
        e.hook(0x620BB0, lambda h: 0x4000, 1)
        e.hook(0x463740, lambda h: 0x4000, 1)
        e.hook(0x61AB00, lambda h: self.case["town"], 1)
        e.hook(0x45ADF0, lambda h: self.spot(self.reg("ecx"))[0], 0)
        e.hook(0x45AE20, lambda h: self.spot(self.reg("ecx"))[1], 0)
        e.hook(0x648A00, lambda h: self.case["point"][0], 1)
        e.hook(0x648A10, lambda h: self.case["point"][1], 1)
        e.hook(0x56E450, lambda h: 1, 1)
        e.hook(0x553540, lambda h: self.target if self.case["unit"] else 0, 2)
        e.hook(0x59FA30, self.missile, 0)

    def spot(self, unit):
        """The subtile of the caster or its target."""
        return self.case["target"] if unit == self.target else self.case["at"]

    def missile(self, h):
        """The missile make: read the record's row and places."""
        record = self.reg("edx")
        self.made.append(" ".join(str(h.s32(record + at)) for at in (0x10, 0x14, 0x18, 0x1C, 0x20)))
        return 1

    def run(self, words):
        """Run one case and return its line."""
        kind, numbers = words[0], [int(word) for word in words[1:]]
        self.made = []
        if kind == "b":
            state, moved, town, level, x, y = numbers
            self.case = {"state": state, "moved": moved, "town": town, "level": level, "at": (x, y)}
            self.e.call(BLAZE_DO, ecx=0x1000, edx=self.unit)
        else:
            cx, cy, px, py, unit, tx, ty, town = numbers
            self.case = {"at": (cx, cy), "point": (px, py), "unit": unit, "target": (tx, ty), "town": town}
            self.e.call(WALL_DO, SKILL, 5, ecx=0x1000, edx=self.unit)
        return "; ".join(self.made) or "-"


MUTANTS = (
    ("Blaze lays fire in town", 0x5C9E3C, b"\x75\x4f", b"\x90\x90"),
    ("Blaze without a new subtile", 0x5C9DAF, b"\x0f\x84\xda\x00\x00\x00", b"\x90" * 6),
    ("Fire Wall's first maker's x added", 0x5C9FAD, b"\x2b\xc8", b"\x03\xc8"),
)

if __name__ == "__main__":
    rig.main(__doc__, "skill_fire_dos.py", gen, Game, MUTANTS)
