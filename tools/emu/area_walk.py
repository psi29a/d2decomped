# SPDX-License-Identifier: GPL-3.0-or-later
"""A skill's area walk (FUN_0056e780: the curses' do 30, Confuse's 61, Attract's 59) as the oracle: which units within
the radius of the cast point it calls back.

    uv run python area_walk.py gen 20000 1 > cases.txt     # `px py r n (ux uy) x n`, subtiles
    uv run python area_walk.py game < cases.txt > game.txt   # each case and `| i j ...` (the units called back, in order)
    ../../build/tests/test_area_walk --area-walk < cases.txt > d2d.txt
    uv run python area_walk.py compare game.txt d2d.txt      # `N cases, M differ`; exit 1 on a difference or a bad input

A case: the cast point (FUN_0056d2c0) and the radius in subtiles, then n units in its room at their subtiles (a monster's
path, FUN_006488c0 / FUN_00648900). FUN_0056e780 runs for real, with its room test FUN_0056b770 (the room's rect a
large one, FUN_00619730). Each line: the case, then the indices of the units it called back (`-` none).
Hooked (inputs, not the claim): the point, the caster's room FUN_00620bb0, the point's room FUN_00463740, the near
list FUN_00619790 (that room alone), the town test FUN_0061ab00 (no), the unit filter FUN_0056b3e0 (each passes),
and the callback (a stub that records the unit).
"""
import random
import sys

import emu

USAGE = "usage: area_walk.py gen N SEED | game < CASES | compare GAME D2D"
CALLBACK = 0x5C3B30                      # Attract's callback's address, hooked to record (it isn't run for real here)


def gen(count, seed):
    rng = random.Random(seed)
    for px, py, r in ((1000, 1000, 0), (1000, 1000, 1), (1000, 1000, 5), (1000, 1000, 12)):
        print(px, py, r, 4, 1000, 1000, 1003, 1004, 1000 + r, 1000, 1000 + r, 1001)
    for _ in range(count):
        px, py, r = rng.randint(100, 2000), rng.randint(100, 2000), rng.randint(0, 30)
        n = rng.randint(1, 8)
        units = []
        for _ in range(n):
            d = max(r + rng.randint(-3, 3), 0)
            units += [px + rng.randint(-d - 1, d + 1), py + rng.randint(-d - 1, d + 1)]
        print(px, py, r, n, *units)


class Rig:
    def __init__(self):
        e = self.e = emu.Emu()
        self.game, self.caster, self.room = e.alloc(0x1000), e.alloc(0x200), e.alloc(0x200)
        self.rect = e.alloc(0x10)
        for k, v in enumerate((0, 0, 0x7fff, 0x7fff)):
            e.w32(self.rect + 4 * k, v)
        self.list = e.alloc(0x10)
        e.w32(self.list, self.room)
        self.case, self.paths, self.called = {}, {}, []
        hooks = ((0x56D2C0, self.point, 2), (0x620BB0, lambda e: self.room, 1), (0x463740, lambda e: self.room, 1),
                 (0x619790, self.near, 3), (0x61AB00, lambda e: 0, 1), (0x619730, lambda e: self.rect, 2),
                 (0x6488C0, lambda e: self.paths[e.arg(0)][0], 1), (0x648900, lambda e: self.paths[e.arg(0)][1], 1),
                 (0x56B3E0, lambda e: 1, 1), (CALLBACK, self.back, 0))
        for addr, fn, nstack in hooks:
            e.hook(addr, fn, nstack)

    def point(self, e):
        e.w32(e.arg(0), self.case["px"])
        e.w32(e.arg(1), self.case["py"])
        return 1

    def near(self, e):
        e.w32(e.arg(1), self.list)
        e.w32(e.arg(2), 1)
        return 1

    def back(self, e):
        self.called.append(self.index[e.mu.reg_read(emu.UC_X86_REG_ECX)])
        return 1

    def run(self, case):
        e = self.e
        self.case, self.paths, self.called, self.index = case, {}, [], {}
        first = 0
        for i, (ux, uy) in enumerate(reversed(case["units"])):         # each made the room list's new head: walked in order
            unit, path = e.alloc(0x100), e.alloc(0x40)
            e.w32(unit, 1)                                                # a monster: a dynamic path
            e.w32(unit + 0x2C, path)
            e.w32(unit + 0xE8, first)
            self.paths[path] = (ux, uy)
            self.index[unit] = len(case["units"]) - 1 - i
            first = unit
        e.w32(self.room + 0x74, first)
        e.call(0x56E780, self.caster, case["r"], CALLBACK, 0, ecx=self.game, edx=0)
        return self.called


def game():
    rig = Rig()
    for line in sys.stdin:
        v = [int(x) for x in line.split()]
        if len(v) < 4 or len(v) != 4 + 2 * v[3]:
            sys.exit(f"bad case: {line.strip()}")
        case = {"px": v[0], "py": v[1], "r": v[2], "units": [(v[4 + 2 * k], v[5 + 2 * k]) for k in range(v[3])]}
        got = rig.run(case)
        print(line.strip(), "|", " ".join(map(str, got)) if got else "-")


def compare(game_path, d2d_path):
    def read(path):
        records = []
        for number, line in enumerate(open(path), 1):
            if not line.strip():
                continue
            case, sep, picks = line.strip().partition(" | ")
            try:
                fields = [int(f) for f in case.split()]
                if not sep or len(fields) < 4 or fields[3] < 0 or len(fields) != 4 + 2 * fields[3]:
                    raise ValueError
                if picks != "-":
                    indices = [int(p) for p in picks.split()]
                    if not indices or any(i < 0 or i >= fields[3] for i in indices):
                        raise ValueError
            except ValueError:
                sys.exit(f"bad record, {path}:{number}: {line.strip()}")
            records.append(line.strip())
        return records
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
