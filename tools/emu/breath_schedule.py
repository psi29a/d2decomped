# SPDX-License-Identifier: GPL-3.0-or-later
"""A monster breath (srvstfunc 53 FUN_005cc240, srvdofunc 95 FUN_005cc4e0) run in game.exe: the frames its flames
are made at and the frame its mode ends, from the cast's start.

    D2_MPQ_DIR=<folder with bin/game.exe> uv run python breath_schedule.py gen N SEED > cases.txt
    D2_MPQ_DIR=... uv run python breath_schedule.py game [--diablight] < cases.txt > game.txt
    ../../build/tests/test_breath_schedule --breath-schedule < cases.txt > d2d.txt
    uv run python breath_schedule.py compare game.txt d2d.txt     # `N cases, M differ`; exit 1 on a difference

A case: `calc2 calc3 action tail gone fail natural` - the skill's calc2 (the breath's length) and calc3 (frames
between flames) as FUN_00646ca0 returns them, the frame of the mode's action (the first do) after the start, the
monster's MonStats2 byte +0x108 (frames from the breath's end to its mode's end), the frame state 0xc goes (-1 never),
the frame the target's point can't be had (FUN_0056d2c0 fails; -1 never) and the frame the mode's own end (event 1)
is queued at (its animation's length; -1 none). Frames count from the start (0).
`--diablight` runs DiabLight's do (srvdofunc 152, FUN_005cc690: the same steps) in FUN_005cc4e0's place.
Runs natively: FUN_005cc240, FUN_005cc4e0, FUN_005cc3b0 (the end), the node's FUN_00644560 / FUN_006444a0.
Hooked: FUN_00620250 (the node), FUN_00646ca0 (calc2 / calc3 by the field asked), FUN_00639df0 / FUN_00639db0
(state 0xc), FUN_0046ace0 (the missile row), FUN_0045adf0 / FUN_0045ae20, FUN_0056d2c0 (the point), FUN_0059fa30
(a flame made: recorded), FUN_005cc2e0 (its range), FUN_005cc440, FUN_00540e60 / FUN_005417d0 (the queue).
Each line: the case, then ` | ` the flames' frames (comma separated, `-` none) and the first mode end event left
(-1 none).
"""
# gaps-runs: 005cc240, 005cc3b0, 005cc4e0, 005cc690, 006444a0, 00644560
import random
import sys

import emu

START = 1000
SKILL, MISSILE, LVL = 1, 2, 1


class World:
    def __init__(self):
        e = self.e = emu.Emu()
        self.game, self.unit, self.node = e.alloc(0x400), e.alloc(0x400), e.alloc(0x100)
        self.missile, self.mrow = e.alloc(0x100), e.alloc(0x200)
        tables = e.alloc(0xc00)
        self.rows = e.alloc(0x23c * 4)
        self.monstats, self.monstats2 = e.alloc(0x1a8 * 2), e.alloc(0x134 * 2)
        e.w32(tables + 0xba0, 4); e.w32(tables + 0xb98, self.rows)
        e.w32(tables + 0xb6c, 4)
        e.w32(tables + 0xa80, 2); e.w32(tables + 0xa78, self.monstats)
        e.w32(tables + 0xa98, 2); e.w32(tables + 0xa90, self.monstats2)
        e.mu.mem_write(self.monstats + 0x1a8 + 0x18, (1).to_bytes(2, "little"))   # row 1 -> MonStats2 row 1
        e.mu.mem_write(self.rows + 0x23c * SKILL + 0x48, MISSILE.to_bytes(2, "little"))
        e.w32(self.rows + 0x23c * SKILL + 0x13c, 0xc2c2)   # calc2's and calc3's fields, told apart by the hook
        e.w32(self.rows + 0x23c * SKILL + 0x140, 0xc3c3)
        e.w32(0x744304, tables)
        e.w32(self.unit, 1); e.w32(self.unit + 4, 1)
        e.hook(0x620250, lambda x: self.node, 1)
        e.hook(0x646ca0, lambda x: self.calc[x.arg(1)], 4)
        e.hook(0x639df0, lambda x: int(x.arg(1) == 0xc and (self.gone < 0 or self.now < self.gone)), 2)
        e.hook(0x639db0, lambda x: 0, 3)
        e.hook(0x46ace0, lambda x: self.mrow, 0)
        e.hook(0x45adf0, lambda x: 500, 0)
        e.hook(0x45ae20, lambda x: 500, 0)
        e.hook(0x56d2c0, lambda x: int(self.fail < 0 or self.now < self.fail), 2)
        e.hook(0x59fa30, lambda x: (self.flames.append(self.now - START), self.missile)[1], 0)
        e.hook(0x5cc2e0, lambda x: 1, 2)
        e.hook(0x5cc440, lambda x: 0, 0)
        e.hook(0x540e60, lambda x: (self.clear(x.arg(0), x.arg(1)), 0)[1], 2)
        e.hook(0x5417d0, lambda x: (self.queue.append((x.arg(0), x.arg(1))), 0)[1], 4)

    def clear(self, kind, param):
        self.queue[:] = [entry for entry in self.queue if entry[0] != kind]

    def run(self, case, do=0x5cc4e0):
        e = self.e
        calc2, calc3, action, tail, self.gone, self.fail, natural = case
        self.gone = self.gone + START if self.gone >= 0 else -1
        self.fail = self.fail + START if self.fail >= 0 else -1
        self.calc = {0xc2c2: calc2, 0xc3c3: calc3}
        e.mu.mem_write(self.monstats2 + 0x134 + 0x108, bytes([tail]))
        e.mu.mem_write(self.node, bytes(0x100))
        self.flames, self.queue = [], []
        self.now = START
        e.w32(self.game + 0xa8, START)
        e.call(0x5cc240, SKILL, LVL, ecx=self.game, edx=self.unit)
        if natural >= 0:
            self.queue.append((1, START + natural))              # the mode's own end
        self.queue.append((0, START + action))                   # the mode's action: the first do
        end = -1
        while True:
            dos = sorted(frame for kind, frame in self.queue if kind == 0)
            if not dos:
                break
            self.now = dos[0]
            self.queue.remove((0, self.now))
            e.w32(self.game + 0xa8, self.now)
            e.call(do, SKILL, LVL, ecx=self.game, edx=self.unit)
            if len(self.flames) > 300:
                raise SystemExit(f"case {' '.join(map(str, case))}: past 300 flames with a do still queued")
        ends = [frame for kind, frame in self.queue if kind == 1]
        end = min(ends) - START if ends else -1
        return self.flames, end


def gen(count, seed):
    if count < 0:
        sys.exit("gen: the case count can't be negative")
    rng = random.Random(seed)
    out = []
    for calc2 in (-3, 0, 1, 2, 15, 40):
        for calc3 in (-1, 0, 1, 2, 3, 5):
            for action in (0, 1, 6, 14, 15, 16):
                for natural in (-1, action + 1, 17, 60):
                    out.append((calc2, calc3, action, 11, -1, -1, natural))
    while len(out) < count:
        action = rng.randint(0, 30)
        out.append((rng.choice((rng.randint(-2, 60), 15)), rng.choice((rng.randint(-1, 8), 2, 3)), action,
                    rng.choice((0, 11, rng.randint(0, 40))), rng.choice((-1, -1, rng.randint(0, 50))),
                    rng.choice((-1, -1, -1, rng.randint(0, 50))), rng.choice((-1, action + rng.randint(1, 40)))))
    for case in out[:count]:
        print(*case)


def game(diablight=False):
    world = World()
    for text in sys.stdin:
        if not text.strip():
            continue
        case = tuple(int(v) for v in text.split())
        flames, end = world.run(case, 0x5cc690 if diablight else 0x5cc4e0)
        print(" ".join(map(str, case)), "|", ",".join(map(str, flames)) or "-", end)


def compare(game_path, d2d_path):
    def lines(path):
        out = []
        with open(path) as rows:
            for number, text in enumerate(rows, 1):
                if not text.strip():
                    continue
                if " | " not in text:
                    sys.exit(f"{path}:{number}: a malformed row: {text.rstrip()}")
                out.append(text.rstrip("\n"))
        return out
    want, got = lines(game_path), lines(d2d_path)
    if len(want) != len(got):
        print(f"{len(want)} game.exe lines, {len(got)} d2d lines")
        return 1
    bad = [(a, b) for a, b in zip(want, got, strict=True) if a != b]
    for a, b in bad[:10]:
        print(f"game.exe {a}\nd2d      {b}")
    print(f"{len(want)} cases, {len(bad)} differ")
    return 1 if bad or not want else 0


if __name__ == "__main__":
    command = sys.argv[1] if len(sys.argv) > 1 else ""
    if command == "gen":
        gen(int(sys.argv[2]), int(sys.argv[3]))
    elif command == "game":
        if sys.argv[2:] not in ([], ["--diablight"]):
            sys.exit(f"game: unknown arguments {' '.join(sys.argv[2:])}\n\n{__doc__}")
        game(sys.argv[2:] == ["--diablight"])
    elif command == "compare":
        sys.exit(compare(sys.argv[2], sys.argv[3]))
    else:
        sys.exit(__doc__)
