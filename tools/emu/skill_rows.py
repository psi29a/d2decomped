# SPDX-License-Identifier: GPL-3.0-or-later
"""The Skills.txt row getters and walk velocities, by game.exe's own code on its own loaded tables.

    export D2_MPQ_DIR=/path/to/d2 D2_PATCH_INSTALLER=/path/to/LODPatch_114d.exe
    diff <(uv run python skill_rows.py) <(../../build/tests/test_skill_rows --dump)
    uv run python skill_rows.py --mutation-check

game.exe loads every table (drlg.boot: FUN_00619300), then, nothing hooked:
FUN_00644710 (a skill's reqlevel, 0x7fffffff outside the table), FUN_00645040
(its class, 7 for none), FUN_006459f0 (its AI mana cost at levels 1, 2, 10, 40),
FUN_00646140 / FUN_006460f0 (each class's skill ids) and FUN_0056e5b0 (a
player's and a monster's walk velocity, << 8). The output holds the game's
numbers: print it, don't commit it. --mutation-check reads the loaded rows at
the getters' offsets and at wrong ones, and checks each id outside the table.
"""
import sys

import drlg

DATA_TABLE = 0x744304
REQLEVEL, CLASS, VELOCITY, SKILL_COST = 0x644710, 0x645040, 0x56E5B0, 0x6459F0
CLASS_COUNT, CLASS_SKILL = 0x646140, 0x6460F0
LEVELS = (1, 2, 10, 40)


def signed(value):
    """A 32-bit value as a signed int."""
    value &= 0xFFFFFFFF
    return value - (1 << 32) if value & 0x80000000 else value


class Game:
    def __init__(self):
        """game.exe with the planted world and its hooks."""
        self.e = e = drlg.boot()
        table = e.r32(DATA_TABLE)
        self.skills, self.skill_rows = e.r32(table + 0xBA0), e.r32(table + 0xB98)
        self.monsters = e.r32(table + 0xA80)
        self.unit = e.alloc(0x100)

    def call(self, address, *args, **regs):
        """A getter's signed answer."""
        return signed(self.e.call(address, *[a & 0xFFFFFFFF for a in args], **regs))

    def velocity(self, kind, row):
        """FUN_0056e5b0 on a unit of `kind` and class / row `row`."""
        self.e.w32(self.unit, kind)
        self.e.w32(self.unit + 4, row)
        return self.call(VELOCITY, ecx=self.unit)

    def lines(self):
        """Every getter's answer, a line each."""
        for skill in range(self.skills):
            costs = [self.call(SKILL_COST, skill, level) for level in LEVELS]
            yield f"skill {skill} {self.call(REQLEVEL, skill)} {self.call(CLASS, skill)} " + " ".join(map(str, costs))
        for cls in range(7):
            count = self.call(CLASS_COUNT, cls)
            yield f"class {cls} " + " ".join(str(self.call(CLASS_SKILL, cls, n)) for n in range(count))
        for cls in range(7):
            yield f"walk player {cls} {self.velocity(0, cls) >> 8}"
        for row in range(self.monsters):
            yield f"walk monster {row} {self.velocity(1, row) >> 8}"


def mutation_check():
    """A baseline run against the reading, then each mutant must be caught."""
    game = Game()
    e = game.e
    n = game.skills
    for skill in (-1, n, n + 1, 0x7FFFFFFF):
        if game.call(REQLEVEL, skill) != 0x7FFFFFFF or game.call(CLASS, skill) != 7:
            raise SystemExit(f"skill_rows: an id of {skill} isn't refused")
    for cls, at in ((7, 0), (0xFFFFFFFF, 0), (0, -1), (0, game.call(CLASS_COUNT, 0))):
        if game.call(CLASS_SKILL, cls, at) != -1:
            raise SystemExit(f"skill_rows: class {cls} skill {at} isn't -1")
    if game.velocity(2, 0) != 0x600 or game.velocity(0, 7) != 0x600:
        raise SystemExit("skill_rows: a unit with no row doesn't walk at 0x600")

    def field(skill, offset, size):
        """A signed field of a loaded Skills row."""
        return int.from_bytes(e.read(game.skill_rows + skill * 0x23C + offset, size), "little", signed=True)

    def cost(skill, level, mana_at=0x18A, per_level_at=0x18C, shift_at=0x188):
        """The mana formula over the row's bytes."""
        shifted = signed((field(skill, mana_at, 2) + field(skill, per_level_at, 2) * (level - 1)) << (field(skill, shift_at, 1) & 31))
        return max(shifted >> 8, 0)

    checks = {
        "reqlevel at +0x174": (lambda s: game.call(REQLEVEL, s), lambda s: field(s, 0x174, 2), lambda s: field(s, 0x176, 2)),
        "class at +0xc": (lambda s: game.call(CLASS, s), lambda s: field(s, 0xC, 1) if field(s, 0xC, 1) >= 0 else 7, lambda s: field(s, 0xC, 1)),
        "mana at +0x188..0x18c": (lambda s: game.call(SKILL_COST, s, 10), lambda s: cost(s, 10), lambda s: cost(s, 10, per_level_at=0x18A)),
    }
    for name, (got, want, mutant) in checks.items():
        if any(got(s) != want(s) for s in range(n)):
            raise SystemExit(f"skill_rows: {name} differs")
        wrong = sum(got(s) != mutant(s) for s in range(n))
        if not wrong:
            raise SystemExit(f"skill_rows: the mutant of {name} was not caught")
        print(f"caught: {name}: {wrong} skills differ under the mutant")
    print(f"ok: {n} skills, {game.monsters} monsters")


if __name__ == "__main__":
    if sys.argv[1:] == ["--mutation-check"]:
        mutation_check()
    elif not sys.argv[1:]:
        print("\n".join(Game().lines()))
    else:
        sys.exit(__doc__)
