# SPDX-License-Identifier: GPL-3.0-or-later
"""game.exe 1.14d's bounded pather (path type 0: a charge right after a get-hit, drlg.md) against the model below.

    uv run python drlg_bounded_path.py [cases] [seed]
    uv run python drlg_bounded_path.py --mutation-check

FUN_0067ad00 runs whole, with FUN_0067aaa0, FUN_0067a740, FUN_0067a690, FUN_0067a630 and FUN_0067a9f0, on random walls in
one room or two that touch. Hooks: the collision test (FUN_0064d910: the walls) and the rooms' subtile boxes
(FUN_00619730). Compared: the points and their count. d2d has no port of it: the model is what one would follow.
--mutation-check changes the model in turn: every change must show.
"""
# gaps-runs: 0067ad00, 0067aaa0, 0067a740, 0067a690, 0067a630, 0067a9f0
import random
import struct
import sys

import emu
from _mutants import mutant, report

STEPS = ((1, 0), (1, 1), (0, 1), (-1, 1), (-1, 0), (-1, -1), (0, -1), (1, -1))      # 0x6f1958
TURNS = ((0, 1, 6, 3, 4, 5, 2, 7), (0, 1, 6, 3, 1, 3, 6, 1), (0, 1, 1, 1, 1, 1, 2, 7), (1, 1, 1, 1, 1, 3, 6, 1),       # 0x6f17d8
         (6, 4, 3, 6, 1, 3, 2, 7), (7, 7, 7, 7, 7, 5, 2, 7), (0, 7, 7, 7, 7, 5, 2, 7), (0, 7, 2, 5, 7, 5, 2, 7))
NODES, TRIES, LONGEST = 900, 10000, 0x4D


def walk(start, end, box, near, limit, blocked, toward):
    """The points, none at all when they number one (a clear straight line) or over 77."""
    left, top, wide, high = box
    grid = {}

    def guess(spot):
        across, along = abs(end[0] - spot[0]), abs(end[1] - spot[1])
        return min(across, along) + 2 * max(across, along)

    def turn(node):
        node["turn"] += 1
        if node["turn"] < 8:                                       # past the row the way is never tried
            node["way"] = (node["way"] + TURNS[node["row"]][node["turn"]]) & 7

    def back(nodes):
        """FUN_0067a690: the next way from here, or from the last one with a way left."""
        node = nodes[-1]
        if node["tries"] < 4:
            turn(node)
        node["tries"] += 1
        while node["tries"] == 5:
            nodes.pop()
            if not nodes:
                return False
            node = nodes[-1]
            turn(node)
            node["tries"] += 1
        return True

    def search(bound):
        nodes = [dict(spot=start, cost=0, row=0, turn=0, tries=-3, way=toward(start, end) & 7)]
        for _ in range(TRIES):
            node = nodes[-1]
            x, y = node["spot"]
            if node["spot"] == end or not (left <= x <= left + wide and top <= y <= top + high):
                return nodes
            step = STEPS[node["way"]]
            spot = x + step[0], y + step[1]
            if spot not in grid and blocked(*spot):
                grid[spot] = 1
                fits = False
            else:
                cost = node["cost"] + (3 if step[0] and step[1] else 2)
                fits = grid.get(spot, cost) >= cost
                if fits:
                    grid[spot] = cost
                    fits = cost + guess(spot) <= bound
            if not fits:
                if not back(nodes):
                    return None
                continue
            if len(nodes) == NODES:
                return None
            row = toward(spot, end) - node["way"] & 7
            nodes.append(dict(spot=spot, cost=cost, row=row, turn=0, tries=0, way=node["way"] + TURNS[row][0] & 7))
            if guess(spot) < near:
                return nodes
        return None

    bound = guess(start)
    last = max(bound, limit)
    nodes = search(bound)
    while nodes is None and bound + 5 < last:
        bound += 5
        nodes = search(bound)
    if nodes is None:
        return []
    points, before = [], None
    for older, newer in zip(nodes[-2::-1], nodes[:0:-1], strict=True):
        way = newer["spot"][0] - older["spot"][0], newer["spot"][1] - older["spot"][1]
        if way != before:
            points.append(newer["spot"])
        before = way
    return points[::-1] if 2 <= len(points) <= LONGEST else []


class Rig:
    def __init__(self):
        self.e = e = emu.Emu()
        self.args, self.path, self.room, self.other = e.alloc(0x60), e.alloc(0x400), e.alloc(0x100), e.alloc(0x100)
        self.pair = e.alloc(16)
        self.boxes = {}
        e.hook(0x64D910, lambda e: int(self.wall(e.arg(1), e.arg(2))), 5)
        e.hook(0x619730, self.box, 2)

    def box(self, e):
        for at, value in enumerate(self.boxes[e.arg(0)]):
            e.w32(e.arg(1) + 4 * at, value)
        return 0

    def toward(self, spot, end):
        """FUN_00678d10, run by itself: the way it would try first."""
        pack = lambda place: struct.unpack("<I", struct.pack("<HH", *place))[0]
        return self.e.call(0x678D10, pack(spot), pack(end))

    def run(self, case):
        start, end, box, other, near, limit, self.wall = case
        e = self.e
        self.boxes = {self.room: box, self.other: other or box}
        words = {0: start[0] | start[1] << 16, 4: end[0] | end[1] << 16, 8: self.room, 0xC: self.other if other else self.room, 0x14: near, 0x1C: limit, 0x20: 0, 0x28: 1, 0x2C: 0x3C01, 0x30: self.path}
        for at, value in words.items():
            e.w32(self.args + at, value)
        count = e.call(0x67AD00, regs={"ecx": self.args})
        return [(e.r32(self.path + 0x9C + 4 * at) & 0xFFFF, e.r32(self.path + 0x9C + 4 * at) >> 16) for at in range(count)]


def searched(box, other):
    """The rooms' box with 10 more a side (FUN_0067ad00); past the start's room it's as it is on that axis."""
    left, top, wide, high = box
    if other:
        right, low = max(box[0] + wide, other[0] + other[2]), max(box[1] + high, other[1] + other[3])
        left, top = min(box[0], other[0]), min(box[1], other[1])
        near_wide, near_high = right - left, low - top
    else:
        near_wide, near_high = wide, high
    out = [left, top, near_wide, near_high]
    if near_wide == wide:
        out[0], out[2] = left - 10, wide + 20
    if near_high == high:
        out[1], out[3] = top - 10, high + 20
    return tuple(out)


def cases(count, seed):
    rng = random.Random(seed)
    for number in range(count):
        box = (1000, 2000, rng.choice((40, 48)), 40)
        other = rng.choice((None, None, (box[0] + box[2], 2000, 40, 40), (1000, 1960, box[2], 40), (960, 2040, 40, 40)))
        start = rng.randrange(1000, 1000 + box[2]), rng.randrange(2000, 2040)
        within = other or box
        end = rng.randrange(within[0], within[0] + within[2]), rng.randrange(within[1], within[1] + within[3])
        if number % 5 == 0:                                       # straight ahead
            end = (end[0], start[1]) if number % 2 else (start[0], end[1])
        if number % 3 == 0:
            end = start[0] + rng.randrange(-6, 7), start[1] + rng.randrange(-6, 7)
        if start == end:
            continue
        if number % 7 == 0:                                       # a wall across a small room and past it: out of the box
            box, other, start, end = (1000, 2000, 8, 8), None, (1002, 2000 + rng.randrange(8)), (1006, 2000 + rng.randrange(8))
            if number % 2:
                yield start, end, box, other, 1, 200, lambda x, y: x == 1004
            else:                                                 # a corridor away from the target, out past the right side
                yield end, start, box, other, 1, 200, lambda x, y, end=end: x < 1006 or y != end[1]
            continue
        if number % 7 == 1:                                       # one way out of the start
            door = rng.choice(STEPS)
            yield start, end, box, other, 1, 0x46, lambda x, y, start=start, door=door: max(abs(x - start[0]), abs(y - start[1])) == 1 and (x - start[0], y - start[1]) != door
            continue
        share, salt = rng.choice((0, 0, 5, 15, 30, 45)), rng.randrange(1 << 30)
        yield start, end, box, other, rng.choice((1, 1, 2, 0)), rng.choice((0x46, 0x46, 0, 200)), lambda x, y, share=share, salt=salt: random.Random(x * 70001 + y * 131 + salt).randrange(100) < share


MUTANTS = (("(3 if step[0] and step[1] else 2)", "(2 if step[0] and step[1] else 2)"), ("fits = grid.get(spot, cost) >= cost", "fits = grid.get(spot, cost) > cost - 1 or True"),
           ("tries=-3", "tries=0"), ("bound + 5 < last", "bound + 5 <= last - 5"), ("bound += 5", "bound += 4"), ("guess(spot) < near", "guess(spot) <= near"), ("<= bound", "< bound"),
           ("2 <= len(points)", "1 <= len(points)"), ('node["tries"] == 5', 'node["tries"] == 4'), ("last = max(bound, limit)", "last = bound"), ("left + wide", "left + wide - 1"))


def main():
    numbers = [int(word) for word in sys.argv[1:] if word.isdigit()]
    count, seed = (numbers + [3000, 7][len(numbers):])[:2]
    planted = {f"{old} -> {new}": mutant(walk, old, new) for old, new in MUTANTS} if "--mutation-check" in sys.argv else {}
    caught = dict.fromkeys(planted, False)
    rig, bad, ran, found, empty = Rig(), 0, 0, 0, 0
    for case in cases(count, seed):
        if ran and ran % 1000 == 0:
            rig = Rig()             # with the mutants, Unicorn crashes on Windows past some 1,500 cases in one emulator
        start, end, box, other, near, limit, wall = case
        real = rig.run(case)
        given = (start, end, searched(box, other), 2 * near, limit, wall, rig.toward)
        own = walk(*given)
        ran += 1
        found += bool(real)
        empty += not real and not any(wall(x, y) for x in range(min(start[0], end[0]), max(start[0], end[0]) + 1) for y in range(min(start[1], end[1]), max(start[1], end[1]) + 1))
        if own != real:
            bad += 1
            if bad < 4:
                print(f"DIFFERS {start} -> {end} in {box}, {other}: near {near} limit {limit}\n  game.exe {real}\n  model    {own}")
        for label, model in planted.items():
            caught[label] = caught[label] or model(*given) != real
    print(f"{ran} cases, {bad} differ; {found} with a path, {empty} with none and nothing in the way")
    sys.exit(1 if bad else report(caught) if planted else 0)


if __name__ == "__main__":
    main()
