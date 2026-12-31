# SPDX-License-Identifier: GPL-3.0-or-later
"""Four monster dos by game.exe's own code: the egg a maggot lays (srvdofunc 87, FUN_005cb3c0), the egg's hatch (84,
FUN_005cafa0), a corpse eaten (108, FUN_005cdc10) and the Lightning Spire's nova (106, FUN_005cd870).

    uv run python skill_mon_lays.py gen N SEED > cases.txt
    uv run python skill_mon_lays.py game cases.txt > g.txt
    ../../build/tests/test_skill_mon_lays --cases cases.txt | diff g.txt -
    uv run python skill_mon_lays.py inc 40 1 > ../../tests/skill_mon_lays_cases.inc
    uv run python skill_mon_lays.py --mutation-check

A case line is `l x y tx ty px py` (the maggot's subtile, its target's now, the point the cast kept, which game.exe
never reads), `h count open` (calc1, on open ground or on ground where nothing fits), `e what pct corpse life max`
(what it's at: m a dead monster, a a live one, n nothing; calc1; lives in 256ths) or `n target` (the spire's target:
a live one or n none). `game` prints the egg's subtile; the young made, each one's mode, and `dies`; the
eater's life after; the count of the nova's missiles and each one's aim from the spire in subtiles.

The four dos run as in the exe, with FUN_00621dc0 (the direction), FUN_0063e7a0 / FUN_0063e7e0 and their tables, the
nova's FUN_0056d400 and its tables, and MulDiv (FUN_00483360).
Hooked (not the claim): the target (FUN_00553540), the positions (FUN_0045adf0 / FUN_0045ae20, FUN_006488c0 /
FUN_00648900), the spawn's row and mode (FUN_0056e620), the unit makes (FUN_005b2f20, FUN_005b23c0, their places and
modes read), the egg's death (FUN_0057ccb0), the used skill (FUN_00620250), the calcs (FUN_00646ca0), the hireling
test (FUN_0063ee90), the corpse's removal (FUN_00620bb0, FUN_0061a270, FUN_00555600), the lives (FUN_00625d10,
FUN_00625480, FUN_00627260) and the missile make (FUN_0059fa30, its aim read).
"""
import random

import _skill_dos_rig as rig

# gaps-runs: 005cb3c0 005cafa0 005cdc10 005cd870 00621dc0 0064fdc0 0063e7a0 0063e7e0 0056d400 00483360

LAY, HATCH, EAT, NOVA, SKILL, CALC1 = 0x5CB3C0, 0x5CAFA0, 0x5CDC10, 0x5CD870, 87, 0x1111
YOUNG, NORMAL_MODE = 5, 1
MODES = {1: "NU", 8: "S1"}


def gen(count, seed):
    """Write `count` random cases of each kind from `seed`."""
    rng = random.Random(seed)
    for _ in range(count):
        x, y = rng.randint(50, 100), rng.randint(50, 100)
        print("l", x, y, x + rng.randint(-30, 30), y + rng.randint(-30, 30), x + rng.randint(-30, 30), y + rng.randint(-30, 30))
        print("h", rng.randint(0, 12), int(rng.random() < 0.85))
        top = rng.randint(2, 4000) << 8
        print("e", rng.choice("mmmman"), rng.choice((33, rng.randint(1, 100), rng.randint(100, 300))),
              rng.randint(256, 4000 << 8), rng.randint(1, top), top)
        print("n", rng.choice("aan"))


class Game(rig.Rig):
    """game.exe with what the four dos call outside the claim hooked."""
    def __init__(self):
        """Plant the row and the hooks."""
        super().__init__()
        e = self.e
        row = e.view("skill", self.row(SKILL))
        row.srvmissilea, row.calc1 = 7, CALC1
        self.unit, self.target, self.young = e.alloc(0x200), e.alloc(0x200), e.alloc(0x200)
        for unit in (self.unit, self.target):
            e.view("unit", unit).path = e.alloc(0x40)
        self.made, self.places, self.aims, self.dies = [], [], [], False
        self.at, self.to, self.count, self.open, self.lives, self.has = (0, 0), (0, 0), 0, 1, {}, 1
        e.hook(0x553540, lambda h: self.target if self.has else 0, 2)
        e.hook(0x45ADF0, lambda h: self.spot(self.reg("ecx"))[0], 0)
        e.hook(0x45AE20, lambda h: self.spot(self.reg("ecx"))[1], 0)
        e.hook(0x6488C0, lambda h: self.at[0], 1)
        e.hook(0x648900, lambda h: self.at[1], 1)
        e.hook(0x56E620, self.spawn, 5)
        e.hook(0x5B2F20, self.lay, 6)
        e.hook(0x5B23C0, self.hatch, 4)
        e.hook(0x57CCB0, self.kill, 2)
        e.hook(0x620250, lambda h: 0x3000, 1)
        e.hook(0x646CA0, lambda h: self.count, 4)
        e.hook(0x63EE90, lambda h: 0, 1)
        e.hook(0x620BB0, lambda h: 0x4000, 1)
        e.hook(0x61A270, lambda h: 0, 3)
        e.hook(0x555600, lambda h: 0, 0)
        e.hook(0x625D10, lambda h: self.lives[h.arg(0)][1], 1)
        e.hook(0x625480, lambda h: self.lives[h.arg(0)][0], 3)
        e.hook(0x627260, self.set_life, 4)
        e.hook(0x59FA30, self.missile, 0)

    def spot(self, unit):
        """The subtile of the caster or its target."""
        return self.to if unit == self.target else self.at

    def spawn(self, h):
        """The spawn's row and mode."""
        h.w32(h.arg(2), NORMAL_MODE)
        return YOUNG

    def lay(self, h):
        """The egg's make: read its place."""
        self.places.append((h.arg(0), h.arg(1)))
        return self.young

    def hatch(self, h):
        """One young's make: fits on open ground, nowhere else."""
        if not self.open:
            return 0
        self.made.append(MODES[h.arg(1)])
        return self.young

    def kill(self, h):
        """The egg's death."""
        self.dies = True
        return 0

    def set_life(self, h):
        """The eater's life, as written."""
        self.lives[h.arg(0)][0] = h.arg(2)
        return 0

    def missile(self, h):
        """The missile make: read the aim."""
        record = self.reg("edx")
        self.aims.append(f"{h.s32(record + 0x1C)}:{h.s32(record + 0x20)}")
        return 1

    def run(self, words):
        """Run one case and return its line."""
        kind, e = words[0], self.e
        self.made, self.places, self.aims, self.dies, self.has = [], [], [], False, 1
        target = e.view("unit", self.target)
        e.view("unit", self.unit).type = 1
        target.type, target.mode = 1, 0
        do = {"l": LAY, "h": HATCH, "e": EAT, "n": NOVA}[kind]
        if kind == "l":
            x, y, tx, ty, _, _ = map(int, words[1:])
            self.at, self.to = (x, y), (tx, ty)
        elif kind == "h":
            self.count, self.open = map(int, words[1:])
        elif kind == "e":
            what = words[1]
            pct, corpse, life, top = map(int, words[2:])
            self.count, self.has = pct, int(what != "n")
            target.mode = 0xC if what == "m" else 1
            self.lives = {self.unit: [life, top], self.target: [0, corpse]}
        else:
            self.has = int(words[1] != "n")
            self.at = (80, 80)
        e.call(do, SKILL, 3, ecx=0x1000, edx=self.unit)
        if kind == "l":
            return " ".join(map(str, self.places[0])) if self.places else "-"
        if kind == "h":
            return " ".join(self.made + (["dies"] if self.dies else []))
        if kind == "e":
            return str(self.lives[self.unit][0])
        return " ".join([str(len(self.aims))] + self.aims)


MUTANTS = (
    ("the egg's ring read from the direction below", 0x5CB464, b"\x0f\xb6\x88\x38\x31\x6e\x00", b"\x0f\xb6\x88\x37\x31\x6e\x00"),
    ("the first young left out of the count", 0x5CB04C, b"\xbf\x01\x00\x00\x00", b"\xbf\x00\x00\x00\x00"),
    ("the young in the spawn's mode, not S1", 0x5CB07B, b"\x6a\x08", b"\x6a\x01"),
    ("the eater's life not capped", 0x5CDCF4, b"\x7d\x0c", b"\x90\x90"),
    ("the nova's ring cut in half", 0x56D4CF, b"\x81\xfe\x00\x01\x00\x00", b"\x81\xfe\x80\x00\x00\x00"),
)

if __name__ == "__main__":
    rig.main(__doc__, "skill_mon_lays.py", gen, Game, MUTANTS)
