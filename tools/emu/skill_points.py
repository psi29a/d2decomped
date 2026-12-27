# SPDX-License-Identifier: GPL-3.0-or-later
"""A skill point spent and Akara's skill reset, by game.exe's own FUN_00570080 and FUN_00570360.

    export D2_MPQ_DIR=/path/to/d2
    uv run python skill_points.py gen 20000 1 > cases.txt
    uv run python skill_points.py game cases.txt > g.txt
    ../../build/tests/test_skill_points --cases cases.txt | diff g.txt -
    uv run python skill_points.py inc 300 1 > ../../tests/skill_points_cases.inc   # the test's fixture
    uv run python skill_points.py --mutation-check

FUN_00570080 (learn) runs for real on a planted Skills row; hooked: the skill
points read and add (FUN_006253b0, FUN_006272b0 on stat 5), the grant
(FUN_00647110), the cost calc and its level (FUN_006439b0, FUN_006442a0,
FUN_00646ca0), the refreshes and the client message. FUN_00570360 (the reset)
runs for real with the class's skill list (FUN_00646140, FUN_006460f0), each
held skill's node and base level, its removal (FUN_0056deb0), the client
message and the two follow-ups hooked. Checked beside the diff, against
game.exe alone: a skpoints calc (+0x170) sets the price, and a grant that
returns nothing gives the points back.

A case line is `seq learn POINTS LEVEL` (answer `seq LEARNED POINTS LEVEL`) or
`seq reset POINTS L0..L29` (answer `seq POINTS L0..L29`), the class's thirty
base skill levels. d2d's side is rules::learn_skill and rules::respec; the
level and prerequisite gate is another function (skill_point_gate.py).
"""
import random
import sys

import emu

LEARN, RESET = 0x570080, 0x570360
DATA_TABLE = 0x744304
SKILL_POINTS = 5
ROW_SIZE = 0x23C
MUTANTS = ("free", "refund_one_short", "refund_first_29")


def gen(count, seed):
    """Case lines: a learn or a reset."""
    rng = random.Random(seed)
    for seq in range(count):
        if rng.random() < 0.5:
            yield f"{seq} learn {rng.choice((-1, 0, 1, 1, 2, 5, 99))} {rng.randrange(0, 20)}"
        else:
            levels = [rng.choice((0, 0, 0, 1, rng.randrange(0, 21))) for _ in range(30)]
            yield f"{seq} reset {rng.randrange(0, 100)} " + " ".join(map(str, levels))


def signed(value):
    """A 32-bit value as a signed int."""
    value &= 0xFFFFFFFF
    return value - (1 << 32) if value & 0x80000000 else value


class Game:
    def __init__(self, exe=None):
        """game.exe with the planted world and its hooks."""
        e = self.e = emu.Emu(exe=exe)
        self.unit, self.game_struct = e.alloc(0x100), e.alloc(0x100)
        table, self.row = e.alloc(0x1000), e.alloc(2 * ROW_SIZE)
        e.w32(DATA_TABLE, table)
        e.w32(table + 0xB98, self.row)
        e.w32(table + 0xBA0, 2)
        self.points, self.levels, self.cost, self.grants = 0, [0] * 30, 1, True

        def stat(e):
            """FUN_006253b0: the skill points."""
            assert_(e.arg(0) == self.unit and e.arg(1) == SKILL_POINTS, "stat read")
            return self.points & 0xFFFFFFFF

        def add(e):
            """FUN_006272b0: add to the skill points."""
            assert_(e.arg(0) == self.unit and e.arg(1) == SKILL_POINTS and e.arg(3) == 0, "stat add")
            self.points += signed(e.arg(2))
            return 0

        def grant(e):
            """FUN_00647110: a level, or nothing when refused."""
            assert_((e.arg(0), e.arg(1)) == (self.unit, 1), "grant")
            if self.grants:
                self.levels[0] += 1
            return 0x1000 if self.grants else 0

        def assert_(cond, what):
            """Stop the run on a call the reading doesn't expect."""
            if not cond:
                raise SystemExit(f"skill_points: unexpected {what}")

        def node(e):                                        # the reset's: a node per held skill, id in EDX
            """FUN_006439b0: the held skill's node."""
            skill = e.mu.reg_read(emu.UC_X86_REG_EDX)
            assert_(e.arg(0) == 0xFFFFFFFF, "find flag")
            if not self.resetting:
                return 0x1000
            return 0x2000 + skill - 100 if self.levels[skill - 100] else 0

        def level(e):
            """FUN_006442a0: the base level."""
            if not self.resetting:
                return 3
            assert_(e.arg(0) == self.unit and e.arg(2) == 0, "a level with bonuses")
            return self.levels[e.arg(1) - 0x2000]

        def remove(e):
            """FUN_0056deb0: drop the skill."""
            skill = e.mu.reg_read(emu.UC_X86_REG_EDX)
            assert_((e.arg(0), e.arg(1)) == (0, 1), "removal args")
            self.levels[skill - 100] = 0
            return 0

        self.resetting = False
        e.hook(0x6253B0, stat, 3)
        e.hook(0x6272B0, add, 4)
        e.hook(0x647110, grant, 2)
        e.hook(0x6439B0, node, 1)
        e.hook(0x6442A0, level, 3)
        e.hook(0x646CA0, lambda e: self.cost & 0xFFFFFFFF, 4)
        e.hook(0x646F20, lambda e: 0, 1)
        e.hook(0x554010, lambda e: self.game_struct, 0)
        e.hook(0x575900, lambda e: 0, 0)
        e.hook(0x5531C0, lambda e: 0, 1)
        e.hook(0x53C4A0, lambda e: 0, 3)
        e.hook(0x643690, lambda e: 0, 1)
        e.hook(0x646D60, lambda e: 0, 2)
        e.hook(0x646140, lambda e: 30, 1)
        e.hook(0x6460F0, lambda e: 100 + e.arg(1), 2)
        e.hook(0x56DEB0, remove, 2)
        e.hook(0x55F500, lambda e: 0, 0)
        e.hook(0x55FDE0, lambda e: 0, 1)

    def learn(self, points, level, calc=-1, cost=1, grants=True):
        """FUN_00570080 on the planted row."""
        self.resetting, self.points, self.levels = False, points, [level] + [0] * 29
        self.cost, self.grants = cost, grants
        self.e.w32(self.row + ROW_SIZE + 0x170, calc & 0xFFFFFFFF)
        took = self.e.call(LEARN, ecx=self.unit, edx=1) & 0xFFFFFFFF
        return took, self.points, self.levels[0]

    def reset(self, points, levels):
        """FUN_00570360 over thirty skills."""
        self.resetting, self.points, self.levels = True, points, list(levels)
        self.e.w32(self.unit, 0)                            # a player
        self.e.w32(self.unit + 4, 3)
        self.e.call(RESET, ecx=self.game_struct, edx=self.unit)
        return self.points, self.levels


def answers(lines, exe=None, mutant=None):
    """game.exe's answer to each case line."""
    game = Game(exe)
    for text in lines:
        seq, kind, points, *levels = text.split()
        points, levels = int(points), list(map(int, levels))
        if kind == "learn":
            took, left, level = game.learn(points, levels[0])
            if game.learn(points, levels[0], calc=0x10, cost=3) != ((1, points - 3, levels[0] + 1) if points >= 3 else (0, points, levels[0])):
                raise SystemExit(f"skill_points: case {seq}: a skpoints calc of 3")
            if game.learn(points, levels[0], grants=False) != (0, points, levels[0]):
                raise SystemExit(f"skill_points: case {seq}: a refused grant kept the point")
            if mutant == "free" and took:
                left += 1
            yield f"{seq} {took} {left} {level}"
        else:
            total, after = game.reset(points, levels)
            if mutant == "refund_one_short" and sum(levels):
                total -= 1
            if mutant == "refund_first_29":
                total -= levels[29]
            yield f"{seq} {total} " + " ".join(map(str, after))


def model(case):
    """The reading, as the mutation check's second witness."""
    seq, kind, points, *levels = case.split()
    points, levels = int(points), list(map(int, levels))
    if kind == "learn":
        took = int(points >= 1)
        return f"{seq} {took} {points - took} {levels[0] + took}"
    return f"{seq} {points + sum(levels)} " + " ".join(["0"] * 30)


def mutation_check(exe=None):
    """A baseline run against the reading, then each mutant must be caught."""
    cases = list(gen(400, 3))
    if list(answers(cases, exe)) != [model(case) for case in cases]:
        raise SystemExit("skill_points: game.exe differs from the reading")
    print("ok: 400 FUN_00570080 / FUN_00570360 cases")
    for mutant in MUTANTS:
        wrong = sum(got != model(case) for got, case in zip(answers(cases, exe, mutant), cases))
        if not wrong:
            raise SystemExit(f"skill_points: mutant {mutant} was not caught")
        print(f"caught: {mutant}: {wrong} cases")


def inc(count, seed, exe=None):
    """Print the test's fixture: game.exe's answers to gen's cases."""
    cases = list(gen(count, seed))
    print(f"// game.exe's FUN_00570080 / FUN_00570360 (tools/emu/skill_points.py inc {count} {seed}): a case line, then its answer.")
    for case, answer in zip(cases, answers(cases, exe)):
        print(f'    {{ "{case}",\n      "{answer}" }},')


def main():
    """Run the command line's verb (the module docstring lists them)."""
    args = sys.argv[1:]
    exe = None
    if "--exe" in args:
        at = args.index("--exe")
        exe = args[at + 1]
        del args[at:at + 2]
    if args == ["--mutation-check"]:
        mutation_check(exe)
    elif len(args) == 3 and args[0] == "gen":
        print("\n".join(gen(int(args[1]), int(args[2]))))
    elif len(args) == 2 and args[0] == "game":
        with open(args[1], encoding="ascii") as file:
            for line in answers(file, exe):
                print(line)
    elif len(args) == 3 and args[0] == "inc":
        inc(int(args[1]), int(args[2]), exe)
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()
