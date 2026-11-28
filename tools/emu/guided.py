# SPDX-License-Identifier: GPL-3.0-or-later
"""A guided missile's frame (pSrvDoFunc 7, FUN_005ae780: Guided Arrow, Bone Spirit) as the oracle: does it end, turn to
its target, or fly on.

    uv run python guided.py gen 20000 1 > cases.txt     # `owner town flags target param1 left apart`
    uv run python guided.py game < cases.txt > game.txt   # each case and `| ends` / `| turns` / `| flies`
    ../../build/tests/test_guided_turn --guided < cases.txt | grep ' | ' > d2d.txt
    uv run python guided.py compare game.txt d2d.txt      # `N cases, M differ`; exit 1 on a difference or a bad input

A case: `owner` (0 none, 1 alive, 2 dead: FUN_00552fd0, FUN_005541b0), `town` (the missile's room is a town's,
FUN_00620bb0 -> FUN_0061ab00), `flags` (FUN_0064a730, the missile data's +0x28: bit 1 it has a target), `target`
(FUN_00553540: 0 none, 1 alive and the owner's foe, 2 dead, 3 not its foe: FUN_005541b0, FUN_00554200), `param1`
(the row's Param1, +0x38), `left` (the frames left, FUN_0064a380: data +0x10) and `apart` (FUN_006416d0, missile
to target). FUN_005ae780 runs for real on a fake Missiles.txt row. It `ends` when it returns 2 without stepping;
it `turns` when it calls FUN_00649970 (path, missile, 0) before the step FUN_005ae1f0; else it `flies`.
Hooked (inputs and side effects, not the claim): those above, FUN_00553490, FUN_00649970 (recorded) and the step
FUN_005ae1f0 (recorded, returns 7).
"""
import random
import sys

import emu

USAGE = "usage: guided.py gen N SEED | game < CASES | compare GAME D2D"
ROW, STEP = 1, 7


def gen(count, seed):
    rng = random.Random(seed)
    for owner in (0, 1, 2):
        for town in (0, 1):
            for flags in (0, 1, 0x420):
                for target in (0, 1, 2, 3):
                    print(owner, town, flags, target, 5, 125, 10)
    for param1 in (-1, 0, 1, 5, 7):
        for left in (0, 1, 3, 5, 10, 123, 125, 128):
            for apart in (0, 3, 4, 5, 24, 25, 100):
                print(1, 0, 1, 1, param1, left, apart)
    for _ in range(count):
        print(rng.choice((1, 1, 1, 0, 2)), int(rng.random() < 0.05), rng.choice((1, 1, 0x21, 0, 0x420)), rng.choice((1, 1, 1, 0, 2, 3)),
              rng.choice((5, 5, rng.randint(-2, 12))), rng.randint(0, 200), rng.choice((rng.randint(0, 30), rng.randint(0, 400))))


class Rig:
    def __init__(self):
        e = self.e = emu.Emu()
        data, rows = e.alloc(0x1000), e.alloc(0x1a4 * 4)
        e.w32(0x744304, data)
        e.w32(data + 0xb64, rows)
        e.w32(data + 0xb6c, 4)
        self.param1 = rows + ROW * 0x1a4 + 0x38
        self.game, self.owner, self.target = e.alloc(0x1000), e.alloc(0x200), e.alloc(0x200)
        self.missile, self.path = e.alloc(0x200), e.alloc(0x200)
        e.w32(self.missile, 3)
        e.w32(self.missile + 4, ROW)
        e.w32(self.missile + 0x2c, self.path)
        self.case, self.turned, self.stepped = {}, [], False
        c = lambda key: (lambda e: self.case[key])
        hooks = ((0x552FD0, lambda e: self.owner if self.case["owner"] else 0, 0), (0x5541B0, self.dead, 0),
                 (0x620BB0, lambda e: 0x1000, 1), (0x61AB00, c("town"), 1), (0x64A730, c("flags"), 1), (0x553490, lambda e: 0, 0),
                 (0x553540, lambda e: self.target if self.case["target"] else 0, 2), (0x554200, lambda e: int(self.case["target"] != 3), 1),
                 (0x64A380, c("left"), 1), (0x6416D0, c("apart"), 2), (0x649970, self.turn, 3), (0x5AE1F0, self.step, 0))
        for addr, fn, nstack in hooks:
            e.hook(addr, fn, nstack)

    def dead(self, e):
        unit = e.mu.reg_read(emu.UC_X86_REG_ECX)
        if unit == self.owner:
            return int(self.case["owner"] == 2)
        assert unit == self.target
        return int(self.case["target"] == 2)

    def turn(self, e):
        assert not self.stepped and (e.arg(0), e.arg(1), e.arg(2)) == (self.path, self.missile, 0)
        self.turned.append(1)
        return 1

    def step(self, e):
        assert e.mu.reg_read(emu.UC_X86_REG_EDX) == self.missile
        self.stepped = True
        return STEP

    def run(self, case):
        self.case, self.turned, self.stepped = case, [], False
        self.e.w32(self.param1, case["param1"] & 0xFFFFFFFF)
        returned = self.e.call(0x5AE780, ecx=self.game, edx=self.missile)
        if not self.stepped:
            assert returned == 2 and not self.turned
            return "ends"
        assert returned == STEP and len(self.turned) <= 1
        return "turns" if self.turned else "flies"


FIELDS = ("owner", "town", "flags", "target", "param1", "left", "apart")


def game():
    rig = Rig()
    for line in sys.stdin:
        values = line.split()
        if len(values) != len(FIELDS):
            sys.exit(f"bad case: {line.strip()}")
        print(line.strip(), "|", rig.run(dict(zip(FIELDS, map(int, values)))))


def compare(game_path, d2d_path):
    read = lambda path: [line.strip() for line in open(path) if " | " in line]
    ours, theirs = read(game_path), read(d2d_path)
    if not ours or len(ours) != len(theirs):
        sys.exit(f"bad input: {len(ours)} game lines, {len(theirs)} d2d lines")
    differ = [(a, b) for a, b in zip(ours, theirs) if a != b]
    for a, b in differ[:10]:
        print(f"game {a}\nd2d  {b}")
    print(f"{len(ours)} cases, {len(differ)} differ")
    sys.exit(1 if differ else 0)


if __name__ == "__main__":
    if len(sys.argv) == 4 and sys.argv[1] == "gen":
        gen(int(sys.argv[2]), int(sys.argv[3]))
    elif len(sys.argv) == 2 and sys.argv[1] == "game":
        game()
    elif len(sys.argv) == 4 and sys.argv[1] == "compare":
        compare(sys.argv[2], sys.argv[3])
    else:
        sys.exit(USAGE)
