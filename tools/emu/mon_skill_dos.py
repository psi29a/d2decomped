# SPDX-License-Identifier: GPL-3.0-or-later
"""Two monster skill dos by game.exe's own code: Andariel's spray aim (srvdofunc 88, FUN_005cb580) and a monster's
random curse (FUN_005ce2b0, do MonCurseCast).

    uv run python mon_skill_dos.py gen N SEED > cases.txt
    uv run python mon_skill_dos.py game cases.txt > g.txt
    ../../build/tests/test_mon_skill_dos --cases cases.txt | diff g.txt -
    uv run python mon_skill_dos.py inc 100 1 > ../../tests/mon_skill_dos_cases.inc
    uv run python mon_skill_dos.py --mutation-check

A case line is `s x y tx ty frame` (Andariel's subtile, the spot her cast keeps, her animation frame) or
`c seed_low seed_high param7` (the caster's seed, the curse rows' Param7). `game` prints, for a spray, the missile's
target offset from her; for a curse, the seed after, the skill cast and its {stat value} pairs.

FUN_005cb580 and FUN_005ce2b0 run as in the exe, with FUN_00621810 (the frame), FUN_00621dc0 and FUN_0064fdc0 (the
64-way direction), FUN_0063e7a0 / FUN_0063e7e0 and the tables 0x6e3140 / 0x6e3188, FUN_006444a0 / FUN_006444d0 (the
skill's kept spot) and the curse table 0x6e3228.
Hooked (not the claim): the unit's used skill (FUN_00620250), its spot (FUN_0045adf0 / FUN_0045ae20,
FUN_006488c0 / FUN_00648900), the missile make (FUN_0059fa30, its parameters read), the rows' calcs (FUN_00646ca0,
FUN_00645c10) and the area walk that would curse the units (FUN_0056e780, its parameters read).
"""
import random
import sys

# gaps-runs: 005cb580 005ce2b0 00621810 00621dc0 0064fdc0 0063e7a0 0063e7e0 006444a0 006444d0

SPRAY, CURSE, RECORD_SIZE, SKILLS = 0x5CB580, 0x5CE2B0, 0x23C, 0x80
CURSES = (66, 72, 82, 87, 91)


def gen(count, seed):
    """Write `count` random cases from `seed`."""
    rng = random.Random(seed)
    for _ in range(count):
        x, y = rng.randint(100, 30000), rng.randint(100, 30000)
        reach = rng.choice((1, 3, 40, 200))
        print("s", x, y, max(x + rng.randint(-reach, reach), 1), max(y + rng.randint(-reach, reach), 1),
              rng.choice((rng.randint(0, 24), rng.randint(3, 13))))
        print("c", rng.getrandbits(32), rng.choice((666, rng.getrandbits(32))), rng.randint(-100, 100))


class Game:
    """game.exe with what the two dos call outside the claim hooked."""
    def __init__(self):
        """Plant the hooks."""
        import emu
        self.e = e = emu.Emu()
        tables = e.alloc(0xC00)
        self.skills = e.alloc(RECORD_SIZE * SKILLS)
        e.w32(0x744304, tables)
        counts = e.view("data_tables", tables)
        counts.skills, counts.skill_count = self.skills, SKILLS
        counts.state_count, counts.missile_count = 0x100, 0x400
        for skill in (20,) + CURSES:
            row = self.row(skill)
            row.srvmissilea, row.auratargetstate = 7, 30
        self.unit, self.used = e.alloc(0x200), e.alloc(0x40)
        e.view("unit", self.unit).path = e.alloc(0x40)
        self.x = self.y = 0
        self.made = self.cursed = None
        e.hook(0x620250, lambda h: self.used, 1)
        for at in (0x45ADF0, 0x6488C0):
            e.hook(at, lambda h: self.x, 0 if at == 0x45ADF0 else 1)
        for at in (0x45AE20, 0x648900):
            e.hook(at, lambda h: self.y, 0 if at == 0x45AE20 else 1)
        e.hook(0x59FA30, self.missile, 0)
        e.hook(0x646CA0, lambda h: 5, 4)
        e.hook(0x645C10, lambda h: 30, 2)
        e.hook(0x56E780, self.walk, 4)

    def row(self, skill):
        """Skills row `skill`, its fields by name."""
        return self.e.view("skill", self.skills + skill * RECORD_SIZE)

    def missile(self, h):
        """The missile make: read the aim."""
        from unicorn.x86_const import UC_X86_REG_EDX
        params = h.mu.reg_read(UC_X86_REG_EDX)
        self.made = (h.s32(params + 0x1C), h.s32(params + 0x20))
        return 1

    def walk(self, h):
        """The area walk: read the stats handed to it."""
        params = h.arg(3)
        self.cursed = [self.e.r32(params + 0x10)]
        for slot in range(6):
            stat = self.e.s32(params + 0x1C + 4 * slot)
            if stat != -1:
                self.cursed += [stat, self.e.s32(params + 0x34 + 4 * slot)]
        return 1

    def run(self, case):
        """Run one case and return its line."""
        e, unit = self.e, self.e.view("unit", self.unit)
        if case[0] == "s":
            self.x, self.y, target_x, target_y, frame = map(int, case[1:])
            unit.type, unit.anim_pos = 1, frame << 8
            e.w32(self.used + 0x18, target_x)
            e.w32(self.used + 0x1C, target_y)
            self.made = None
            e.call(SPRAY, 20, 1, ecx=0x1000, edx=self.unit)
            return f"{self.made[0] - self.x} {self.made[1] - self.y}"
        low, high, param7 = map(int, case[1:])
        unit.seed_low, unit.seed_high = low, high
        for skill in CURSES:
            self.row(skill).param7 = param7
        self.cursed = None
        e.call(CURSE, 0, 1, ecx=0x1000, edx=self.unit)
        return " ".join(map(str, [unit.seed_low, unit.seed_high] + self.cursed))


def read(path):
    """The case lines of a file."""
    with open(path, encoding="utf-8") as cases:
        return [line.split() for line in cases if line.strip()]


def rows(count, seed):
    """`count` cases from `seed`, for the committed include."""
    import contextlib
    import io
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        gen(count, seed)
    return [line.split() for line in out.getvalue().splitlines()]


def mutation_check():
    """Each mutant changes one thing the oracle depends on; a run that matches the plain one anyway fails the check."""
    oracle = Game()
    cases = rows(300, 1)
    plain = [oracle.run(case) for case in cases]
    mutants = (
        ("the spray a frame later", lambda c: c[:5] + [str(int(c[5]) + 1)] if c[0] == "s" else c),
        ("the spray's spot mirrored", lambda c: c[:3] + [str(2 * int(c[1]) - int(c[3])), c[4], c[5]] if c[0] == "s" else c),
        ("the caster's seed one higher", lambda c: ["c", str((int(c[1]) + 1) & 0xFFFFFFFF)] + c[2:] if c[0] == "c" else c),
        ("Param7 one higher", lambda c: c[:3] + [str(int(c[3]) + 1)] if c[0] == "c" else c),
    )
    for name, change in mutants:
        if [oracle.run(change(list(case))) for case in cases] == plain:
            raise SystemExit(f"mutant not caught: {name}")
        print(f"caught: {name}")


def main():
    """gen, game, inc or --mutation-check."""
    args = sys.argv[1:]
    if args[:1] == ["gen"] and len(args) == 3:
        gen(int(args[1]), int(args[2]))
    elif args[:1] == ["game"] and len(args) == 2:
        oracle = Game()
        for case in read(args[1]):
            print(oracle.run(case))
    elif args[:1] == ["inc"] and len(args) == 3:
        oracle = Game()
        print("// Made by tools/emu/mon_skill_dos.py inc: {case line, game.exe's `game` line}.")
        for case in rows(int(args[1]), int(args[2])):
            print(f'{{ "{" ".join(case)}", "{oracle.run(case)}" }},')
    elif args == ["--mutation-check"]:
        mutation_check()
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()
