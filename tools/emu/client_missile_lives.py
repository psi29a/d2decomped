# SPDX-License-Identifier: GPL-3.0-or-later
"""Three client missile functions over a missile's whole life, a frame at a time (game.exe 1.14d): what each does on
which frame, and whether before or after that frame's step.

    uv run python client_missile_lives.py [N] [SEED] [--exe game.exe]         # diffs the model below, N lives of each
    uv run python client_missile_lives.py gen [N] [SEED] > cases              # `do dx dy way_x way_y velocity range p1..p4 seed_lo seed_hi`
    uv run python client_missile_lives.py game cases [--exe game.exe]         # game.exe's lines, as test_client_missile_lives CASES prints d2d's
    uv run python client_missile_lives.py inc [N] [SEED] [--exe game.exe]     # tests/client_missile_lives_cases.inc: each case and its line's FNV-1a
    uv run python client_missile_lives.py --mutation-check [--exe game.exe]   # each defect in the model must differ

# gaps-runs: FUN_004d8400 FUN_004d5090 FUN_004d5dd0

    60  FUN_004d8400 (Hurricane's debris): on an even age a quarter turn on round its centre, (dx, dy) off it
    27  FUN_004d5090 (mephistofirewallmaker): its fire on a subtile the last step entered, a turn each p1'th age
    51  FUN_004d5dd0 (the recycler delays): at age p1 a vine and p3 more within p4 subtiles, at age p2 the explosion

Real: the function, its turn (FUN_00648ad0, FUN_00649970 -> FUN_006492f0, FUN_0064fe40, FUN_0064fc60), its step
(FUN_004d30c0 -> FUN_00650840), its age and its seed, on a missile laid out by hand in one large room. Answered here:
no wall (FUN_0064ed20), that room (FUN_00463740), an owner that isn't the local player (FUN_00463dd0, whose own
missile steps twice on its first frame), the picture's frame, and the maker FUN_004cd540, whose request is recorded.
A line: `x,y` after each step, 16.16 off the start, after what the frame laid as `row@x,y`; the last step is `end`
(FUN_004d2d70). A way grows on its turns: one 100 subtiles off, which FUN_006492f0 stops at, no case here reaches.
"""
import argparse
import random
import sys

import emu
from _mutants import mutant, report
from missiles import cdiv, aim

ENTRY = {60: 0x4D8400, 27: 0x4D5090, 51: 0x4D5DD0}
AT = 1000                                                # the start's subtile, each way
ROW, FIRST, SECOND = 1, 2, 3                             # the missile's row, its CltSubMissile1 and 2
MASK = 0xFFFFFFFF


def s32(word):
    word &= MASK
    return word - (1 << 32) if word >> 31 else word


def model(case, table):
    """The life as d2d runs it."""
    do, off_x, off_y, way_x, way_y, velocity, frames, p1, p2, p3, p4, low, high = case
    middle = (AT << 16) + 0x8000
    x = y = middle
    to_x, to_y = (AT + off_y, AT - off_x) if do == 60 else (AT + way_x, AT + way_y)
    toward = aim(table, x, y, (to_x << 16) + 0x8000, (to_y << 16) + 0x8000)
    entered, seed, line = False, (low, high), []

    def draw():
        nonlocal seed
        product = seed[0] * 0x6AC690C5 + seed[1]
        seed = (product & MASK, product >> 32)
        return seed[0]

    for age in range(frames):
        laid = []
        at_x, at_y = x >> 16, y >> 16
        turn = None
        if do == 60 and age % 2 == 0:
            turn = (at_y - (AT - off_y), (AT - off_x) - at_x)
        if do == 27:
            if entered:
                laid.append((FIRST, at_x, at_y))
            if age % max(p1, 1) == 0:
                pick = draw() & 3
                if pick == 0:
                    way_x, way_y = cdiv((way_x - way_y) * 3, 4), cdiv((way_y + way_x) * 3, 4)
                elif pick == 2:
                    way_x, way_y = cdiv((way_x + way_y) * 3, 4), cdiv((way_y - way_x) * 3, 4)
                turn = (way_x, way_y)
        if do == 51:
            if age == p1:
                laid.append((FIRST, at_x, at_y))
                for _ in range(p3):
                    across = draw() % (2 * p4 + 1)
                    laid.append((FIRST, at_x - p4 + across, at_y - p4 + draw() % (2 * p4 + 1)))
            if age == p2:
                laid.append((SECOND, at_x, at_y))
        if turn:
            toward = aim(table, x, y, ((at_x + turn[0]) << 16) + 0x8000, ((at_y + turn[1]) << 16) + 0x8000)
        speed = s32(velocity * 0x400) >> 6
        x, y = x + (s32(toward[0] * speed) >> 12), y + (s32(toward[1] * speed) >> 12)
        entered = (x >> 16, y >> 16) != (at_x, at_y)
        line.append("".join(f"{row}@{spot_x - AT},{spot_y - AT} " for row, spot_x, spot_y in laid)
                    + (f"{x - middle},{y - middle}" if age < frames - 1 else "end"))
    return " | ".join(line)


MUTATIONS = {
    "debris-odd-ages": ("age % 2 == 0", "age % 2 == 1"),
    "debris-other-way": ("(at_y - (AT - off_y), (AT - off_x) - at_x)", "((AT - off_y) - at_y, at_x - (AT - off_x))"),
    "fire-each-frame": ("if entered:", "if age:"),
    "fire-at-start": ("entered, seed, line = False", "entered, seed, line = True"),
    "maker-turns-a-frame-late": ("age % max(p1, 1) == 0", "age % max(p1, 1) == 1 % max(p1, 1)"),
    "maker-not-at-first": ("age % max(p1, 1) == 0", "age and age % max(p1, 1) == 0"),
    "vines-a-frame-early": ("age == p1", "age + 1 == p1"),
    "vines-a-frame-late": ("age == p1", "age - 1 == p1"),
    "explosion-a-frame-early": ("age == p2", "age + 1 == p2"),
    "one-vine-less": ("range(p3)", "range(p3 - 1)"),
}


class Rig:
    def __init__(self, exe):
        self.game = game = emu.Emu(exe)
        tables, self.rows = game.alloc(0x1000), game.alloc(0x1A4 * 4)
        for offset, value in ((0xB64, self.rows), (0xB6C, 4)):
            game.w32(tables + offset, value)
        game.w32(0x744304, tables)
        game.w32(0x7A0610, 0)
        self.table = [(game.s32(0x6EB7E0 + 12 * index), game.s32(0x6EB7E4 + 12 * index)) for index in range(128)]
        self.missile, self.data, self.path = game.alloc(0x200), game.alloc(0x100), game.alloc(0x300)
        self.owner, self.room = game.alloc(0x200), game.alloc(0x100)
        for index, value in enumerate((0, 0, 0x7FFF, 0x7FFF)):
            game.w32(self.room + 0x4C + 4 * index, value)
        self.laid, self.over = [], False
        for address, answer, pops in ((0x4639D0, self.owner, 0), (0x463DD0, 0, 0), (0x463740, self.room, 1), (0x64ED20, 0, 6), (0x46F060, 0, 0),
                                      (0x6217C0, 0, 1), (0x621310, 0, 1), (0x64A280, 7, 1), (0x64A210, 3, 1), (0x4B9A00, 0, 3)):
            game.hook(address, lambda _, value=answer: value, pops)
        game.hook(0x4CD540, self._make, 0)
        game.hook(0x4D2D70, self._end, 1)

    def _spot(self):
        return self.game.r16(self.path + 2), self.game.r16(self.path + 6)

    def _make(self, cur):
        game, block = self.game, cur.mu.reg_read(emu.UC_X86_REG_ECX)
        spot = (game.s32(block + 0x14), game.s32(block + 0x18)) if game.r32(block) & 1 else self._spot()
        self.laid.append((game.s32(block + 0x10), *spot))
        return 0

    def _end(self, _cur):
        self.over = True
        return 0

    def run(self, case):
        do, off_x, off_y, way_x, way_y, velocity, frames, p1, p2, p3, p4, low, high = case
        game, row = self.game, self.rows + ROW * 0x1A4
        for address, size in ((row, 0x1A4), (self.missile, 0x200), (self.data, 0x100), (self.path, 0x300)):
            game.mu.mem_write(address, bytes(size))
        for offset, value in ((0x1E, FIRST), (0x20, SECOND)):
            game.mu.mem_write(row + offset, value.to_bytes(2, "little"))
        for index, value in enumerate((p1, p2, p3, p4)):
            game.w32(row + 0x58 + 4 * index, value)
        for offset, value in ((0, 3), (4, ROW), (0x10, 1), (0x14, self.data), (0x20, low), (0x24, high), (0x2C, self.path)):
            game.w32(self.missile + offset, value)
        game.w32(self.data + 0xE, frames | frames << 16)                           # its Range, all of it left
        keeps = (AT - off_x, AT - off_y) if do == 60 else (way_x, way_y)
        game.w32(self.data + 0x28, keeps[0])
        game.w32(self.data + 0x2C, keeps[1])
        middle = (AT << 16) + 0x8000
        to_x, to_y = (AT + off_y, AT - off_x) if do == 60 else (AT + way_x, AT + way_y)
        for offset, value in ((0, middle), (4, middle), (0x10, to_x | to_y << 16), (0x1C, self.room), (0x30, self.missile), (0x34, 0x40000), (0x3C, 4),
                              (0x7C, velocity), (0x84, velocity)):
            game.w32(self.path + offset, value)
        if velocity:
            game.call(0x649970, self.path, self.missile, 0)
        line, self.over = [], False
        while not self.over and len(line) < 200:
            self.laid = []
            game.call(ENTRY[do], ecx=self.missile)
            line.append("".join(f"{number}@{x - AT},{y - AT} " for number, x, y in self.laid)
                        + ("end" if self.over else f"{game.s32(self.path) - middle},{game.s32(self.path + 4) - middle}"))
        return " | ".join(line)


def cases(count, seed):
    rng = random.Random(seed)
    for number in range(3 * count):
        do = (60, 27, 51)[number % 3]
        off_x = off_y = way_x = way_y = velocity = p1 = p2 = p3 = p4 = 0
        frames = rng.choice((1, 2, 5, 20, 22, 47, 50))
        if do == 60:
            off_x, off_y = rng.choice(((7, 0), (5, 5), (0, 7), (-5, 5), (-7, 0), (-5, -5), (0, -7), (5, -5)))
            velocity = cdiv((rng.choice((18, 20, rng.randint(1, 40))) << 8) * 75, 100)
        elif do == 27:
            while abs(way_x) + abs(way_y) < 4:
                way_x, way_y = rng.randint(-20, 20), rng.randint(-20, 20)
            velocity = cdiv((rng.choice((8, 8, rng.randint(2, 24))) << 8) * 75, 100)
            p1 = rng.choice((4, 4, 2, 3, 7))
        else:
            p1, p2 = rng.choice(((10, 23), (20, 45), (0, 1), (5, 5), (rng.randint(0, 50), rng.randint(0, 50))))
            p3, p4 = rng.choice(((3, 1), (0, 0), (rng.randint(0, 5), rng.randint(0, 4))))
        yield do, off_x, off_y, way_x, way_y, velocity, frames, p1, p2, p3, p4, rng.getrandbits(32), rng.getrandbits(32)


def fnv(text):
    value = 0x811C9DC5
    for byte in text.encode():
        value = ((value ^ byte) * 0x01000193) & MASK
    return value


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("args", nargs="*")
    parser.add_argument("--exe")
    parser.add_argument("--mutation-check", action="store_true")
    options = parser.parse_args()
    mode = options.args.pop(0) if options.args[:1] and not options.args[0].isdigit() else ""
    if mode == "game":
        rig = Rig(options.exe)
        with open(options.args[0], encoding="ascii") as lines:
            for line in lines:
                print(rig.run(tuple(int(word) for word in line.split())))
        return 0
    numbers = [int(value) for value in options.args]
    count, seed = (numbers + [40 if mode == "inc" else 700, 7][len(numbers):])[:2]
    if mode == "gen":
        for case in cases(count, seed):
            print(*case)
        return 0
    rig = Rig(options.exe)
    lives = [(case, rig.run(case)) for case in cases(count, seed)]
    if mode == "inc":
        print("// tools/emu/client_missile_lives.py inc")
        for case, line in lives:
            print(f"{{ {', '.join(map(str, case[:-2]))}, {case[-2]}u, {case[-1]}u, {fnv(line)}u }},")
        return 0
    if options.mutation_check:
        return report({name: any(line != broken(case, rig.table) for case, line in lives)
                       for name, broken in ((name, mutant(model, old, new)) for name, (old, new) in MUTATIONS.items())})
    wrong = [(case, line) for case, line in lives if line != model(case, rig.table)]
    for case, line in wrong[:5]:
        print("DIFF", *case, "\n  game", line, "\n  d2d ", model(case, rig.table), file=sys.stderr)
    print(f"{len(lives)} lives, {len(wrong)} differ")
    return bool(wrong)


if __name__ == "__main__":
    sys.exit(main())
