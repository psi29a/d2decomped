# SPDX-License-Identifier: GPL-3.0-or-later
"""Where a catapult's spotter calls its strike, FUN_005ee040 with FUN_0064e7e0: the point it rolls, moved to a free spot.

    uv run python catapult_strike.py [--cases 5000] [--seed 1] [--mutation-check]
    uv run python catapult_strike.py --out ../../tests/catapult_strike_cases.inc

# gaps-runs: FUN_005ee040

Each case is a spotter in the middle one of sk_tele_spot's 5 x 5 rooms (40 x 40,
each one's near list the rooms touching it), a target under 0x37 off (its
search, FUN_005dd7f0, takes no player farther) and walls about it. Run for real: FUN_005ee040, its rolls (FUN_0045c390), FUN_0064e7e0,
FUN_0064dea0, FUN_00463740 and the collision test FUN_0064d9b0. Hooked: the
catapult check FUN_005edf70 (not gone), the target's place (FUN_0045adf0,
FUN_0045ae20), the strike FUN_005dead0 and the stand FUN_005de080.

The model is the rule: the point is the target's plus rand(2 x aip4) - aip4 on
each axis. If neither the spotter's room nor its near list holds it, it stands
15: FUN_0064dea0 goes on from the room its first lookup found (0x64df1d), here
none. Else the point itself if its plus meets no bit of 0x805, else rings of 1,
4, 7, ... 49, each spot's room looked up from the last room found. The strike
goes to the spot found, not the point.

--out writes 300 of them for tests/game/test_catapult_strike.cpp: spotter x y,
target x y, aip4, seed, walls (x y w h bits, ...), then the skill (0: it stands
15) and its x y.
"""
import argparse
import os
import random
import struct
import sys
from pathlib import Path

import sk_tele_spot as tele

THINK, FRAME, STATE3 = 0x5EE040, 1000, 1
STRIKES = (287, 288, 303, 304, 305)                              # 0x6e3514
MUTATIONS = ("the point kept", "step 1", "step 4", "a far point searched", "one room for all", "walls only", "the subtile only", "rings to 25")


def make_case(rng):
    spotter = rng.randrange(80, 120), rng.randrange(80, 120)
    while True:
        target = rng.randrange(44, 156), rng.randrange(44, 156)
        near, far = sorted((abs(target[0] - spotter[0]), abs(target[1] - spotter[1])))
        if far + near // 2 < 0x37: break
    spread = rng.choice((2, 5, 8, 12, 20))
    walls = []
    for _ in range(rng.choice((0, 1, 2, 4, 6))):
        wide, high = rng.choice((1, 3, 8, 20)), rng.choice((1, 3, 8, 20))
        walls.append((target[0] - rng.randrange(-4, wide + 4), target[1] - rng.randrange(-4, high + 4), wide, high, rng.choice((1, 4, 0x800, 5, 0x400, 0x18))))
    if rng.random() < 0.25:
        half = rng.choice((15, 30, 45, 60))
        walls.append((target[0] - half, target[1] - half, 2 * half, 2 * half, rng.choice((1, 4, 0x800))))
    clipped = []
    for left, top, wide, high, bits in walls:
        right, bottom = min(left + wide, tele.SIDE), min(top + high, tele.SIDE)
        left, top = max(left, 0), max(top, 0)
        if left < right and top < bottom: clipped.append((left, top, right - left, bottom - top, bits))
    return spotter, target, spread, (rng.getrandbits(32), rng.getrandbits(32)), clipped


def words_of(walls):
    words = {}
    for left, top, wide, high, bits in walls:
        for x in range(left, left + wide):
            for y in range(top, top + high): words[(x, y)] = words.get((x, y), 0) | bits
    return words


def model(case, wrong=None):
    spotter, target, spread, (low, high), walls = case
    words = words_of(walls)
    def step():
        nonlocal low, high
        value = low * 0x6AC690C5 + high
        low, high = value & 0xFFFFFFFF, value >> 32
        return low
    step(); step()                                               # the catapult roll, aip1's
    skill = STRIKES[step() % 5]
    def spread_roll():                                           # FUN_0045c390: a power of two masks, the same as %
        return step() % (2 * spread) - spread
    point = spread_roll() + target[0], spread_roll() + target[1]
    current = [spotter[0] // tele.ROOM, spotter[1] // tele.ROOM]
    def enter(x, y):
        if not (0 <= x < tele.SIDE and 0 <= y < tele.SIDE): return False
        room = [x // tele.ROOM, y // tele.ROOM]
        if abs(room[0] - current[0]) > 1 or abs(room[1] - current[1]) > 1: return False
        if wrong != "one room for all": current[:] = room
        return True
    mask = 1 if wrong == "walls only" else 0x805
    def clear(x, y):
        if not enter(x, y): return False
        around = ((0, 0),) if wrong == "the subtile only" else ((0, 0), (-1, 0), (1, 0), (0, -1), (0, 1))
        return all(0 <= x + dx < tele.SIDE and 0 <= y + dy < tele.SIDE and not words.get((x + dx, y + dy), 0) & mask for dx, dy in around)
    if not enter(*point) and wrong != "a far point searched": return 0, 0, 0
    if wrong == "the point kept" or clear(*point): return skill, *point
    apart = {"step 1": 1, "step 4": 4}.get(wrong, 3)
    for radius in range(1, 25 if wrong == "rings to 25" else 50, apart):
        spots = [(point[0] + side, point[1] + row) for row in range(-radius, radius + 1, apart) for side in (-radius, radius)]
        spots += [(point[0] + column, point[1] + side) for column in range(1 - radius, radius, apart) for side in (-radius, radius)]
        found = [spot for spot in spots if clear(*spot)]
        if found:
            best = min(found, key=lambda spot: abs(spot[0] - point[0]) + abs(spot[1] - point[1]))     # a tie: the first
            return (skill, *best) if enter(*best) else (0, 0, 0)
    return 0, 0, 0


class Rig:
    def __init__(self):
        self.oracle = tele.Oracle()
        machine = self.machine = self.oracle.e
        self.game, self.params, self.control, self.row, self.unit = (machine.alloc(size) for size in (0x200, 0x40, 0x40, 0x200, 0x100))
        self.told = None
        for index, value in ((0, self.control), (2, machine.alloc(0x40)), (7, self.row)): machine.w32(self.params + 4 * index, value)
        machine.w32(self.game + 0xA8, FRAME)
        machine.hook(0x5EDF70, lambda e: 0, 0)
        machine.hook(0x45ADF0, lambda e: self.target[0], 0)
        machine.hook(0x45AE20, lambda e: self.target[1], 0)
        machine.hook(0x5DEAD0, self.strike, 5)
        machine.hook(0x5DE080, self.stand, 1)

    def strike(self, machine):
        if machine.arg(0) != 4 or machine.arg(2): raise RuntimeError("not A1 at a point")
        self.told = machine.arg(1), struct.unpack("<i", struct.pack("<I", machine.arg(3)))[0], struct.unpack("<i", struct.pack("<I", machine.arg(4)))[0]
        return 1

    def stand(self, machine):
        if machine.arg(0) != 15: raise RuntimeError(f"stands {machine.arg(0)}")
        self.told = 0, 0, 0
        return 0

    def run(self, case):
        spotter, self.target, spread, seed, walls = case
        machine = self.machine
        self.oracle.load(words_of(walls))
        self.oracle.here = self.oracle.rooms[(spotter[0] // tele.ROOM, spotter[1] // tele.ROOM)]
        for offset, value in ((0x14, 0), (0x18, 0), (0x1C, STATE3)): machine.w32(self.control + offset, value)
        for slot, value in ((0, 100), (1, 10), (3, spread), (4, 3)): machine.mu.mem_write(self.row + 0x56 + 6 * slot, struct.pack("<h", value))
        machine.w32(self.unit + 0x20, seed[0])
        machine.w32(self.unit + 0x24, seed[1])
        self.told = None
        machine.call(THINK, self.params, ecx=self.game, edx=self.unit, limit=50_000_000)
        if self.told[0] and machine.r32(self.control + 0x1C) != FRAME: raise RuntimeError("the strike's frame isn't kept")
        if not self.told[0] and machine.r32(self.control + 0x1C) != STATE3: raise RuntimeError("a stand kept a frame")
        return self.told


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", help="game.exe 1.14d (else <D2_MPQ_DIR>/bin/game.exe)")
    parser.add_argument("--cases", type=int, default=5000)
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--mutation-check", action="store_true")
    parser.add_argument("--out", help="write the test's cases here")
    args = parser.parse_args()
    if args.exe: os.environ["D2_MPQ_DIR"] = str(Path(args.exe).resolve().parent.parent)
    rig = Rig()
    rng = random.Random(args.seed)
    cases = [make_case(rng) for _ in range(300 if args.out else args.cases)]
    answers = [rig.run(case) for case in cases]
    for number, (case, answer) in enumerate(zip(cases, answers)):
        if answer != model(case): sys.exit(f"FAIL case {number} {case}: game.exe {answer}, model {model(case)}")
    moved = sum(answer[0] != 0 and answer != model(case, "the point kept") for case, answer in zip(cases, answers))
    print(f"ok: {len(cases)} cases, {sum(not answer[0] for answer in answers)} with no strike, {moved} moved")
    for wrong in MUTATIONS if args.mutation_check or args.out else ():
        differ = sum(answer != model(case, wrong) for case, answer in zip(cases, answers))
        if not differ: sys.exit(f"FAIL '{wrong}' not caught")
        print(f"caught '{wrong}': {differ} cases")
    if args.out:
        lines = []
        for (spotter, target, spread, seed, walls), (skill, x, y) in zip(cases, answers):
            text = ", ".join(" ".join(map(str, wall)) for wall in walls)
            lines.append(f'{{ {spotter[0]}, {spotter[1]}, {target[0]}, {target[1]}, {spread}, {seed[0]}u, {seed[1]}u, "{text}", {skill}, {x}, {y} }},')
        Path(args.out).write_text("// Generated by tools/emu/catapult_strike.py --out.\n" + "\n".join(lines) + "\n", newline="\n")


if __name__ == "__main__":
    main()
