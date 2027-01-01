# SPDX-License-Identifier: GPL-3.0-or-later
"""A skill start's line test (Skills.txt lineofsight), by game.exe 1.14d's own FUN_0056f640.

    uv run python skill_sight.py gen [N] [SEED] > cases.txt      # synthetic cases (default 600)
    uv run python skill_sight.py game cases.txt > game.txt       # game.exe's answers (no game data)
    uv run python skill_sight.py inc cases.txt game.txt > ../../tests/skill_sight_cases.inc

tests/test_skill_sight.cpp runs rules::start_sight_open on the same cases. A case:
`id lineofsight kind tx ty cx cy n x y bits ...`: the record's +0x18f byte; the target
(kind 0 none: the caster's path point; 1 a monster, its path's subtile; 2 an object, its
static path's +0xc / +0x10); the target point and the caster's subtile; n collision words
set in one room (origin 100, 100, 24 x 24 subtiles), each `x y bits`.

Game side: a synthetic table block at 0x744304 (one Skills.txt row of 0x23c: flags +5 bit 0
InTown so the town branch passes, +0x18f the case's, srvstfunc +0x2c 0, whose slot at 0x732140
is empty, so a passing start returns 1). FUN_0056f640 (ECX the game, EDX the caster; skill 0,
level 1, and 1 so the mana check FUN_0056c160 is skipped) runs for real, with FUN_0056d2c0,
FUN_00645950 and FUN_0064e260 over the room's collision words. Hooked (not the claim): the
unit's room FUN_00620bb0 (the room), the target FUN_00553540 (the case's unit or none), the
path's subtile FUN_006488c0 / FUN_00648900 and its point FUN_00648a00 / FUN_00648a10 (by the
path pointer), the event FUN_00540e60. Output `id | started`.
"""
# gaps-runs: 0056d2c0 0056f640 00645950 0064e260
import random
import sys

ORIGIN, SIZE = 100, 24


def gen(n, seed):
    rng = random.Random(seed)
    for i in range(n):
        los = rng.choice((0, 1, 2, 3, 4, 4, 4, 4, 5, 6, 7, 255))
        kind = rng.choice((0, 0, 1, 2))
        pick = lambda: ORIGIN + rng.randrange(SIZE)
        tx, ty, cx, cy = pick(), pick(), pick(), pick()
        if rng.random() < 0.06:                      # a point with a 0 coordinate skips the test
            tx, ty = rng.choice(((0, ty), (tx, 0), (0, 0)))
        walls = {}
        for _ in range(rng.choice((0, 2, 6, 12))):   # near the segment, so lines are cut often
            t = rng.random()
            x = round(cx + (tx - cx) * t) if tx else pick()
            y = round(cy + (ty - cy) * t) if ty else pick()
            x, y = min(max(x + rng.choice((-1, 0, 0, 1)), ORIGIN), ORIGIN + SIZE - 1), min(max(y + rng.choice((-1, 0, 0, 1)), ORIGIN), ORIGIN + SIZE - 1)
            walls[(x, y)] = rng.choice((4, 1, 0x800, 8, 0x80, 0x100, 0x400, 0x1000, 0x805, 0x10))
        flat = " ".join(f"{x} {y} {b}" for (x, y), b in walls.items())
        print(i, los, kind, tx, ty, cx, cy, len(walls), flat)


def read(path):
    for line in open(path):
        f = line.split()
        if f: yield f


def game(path):
    import emu
    e = emu.Emu()
    tables, skill, game_unit = e.alloc(0x1000), e.alloc(0x23c), e.alloc(0x200)
    e.w32(0x744304, tables)
    e.w32(tables + 0xb98, skill); e.w32(tables + 0xba0, 1)
    words = e.alloc(SIZE * SIZE * 2)
    coll = e.alloc(0x40); e.w32(coll + 8, SIZE); e.w32(coll + 0x20, words)
    room = e.alloc(0x80); e.w32(room + 0x20, coll)
    for off, v in ((0x4c, ORIGIN), (0x50, ORIGIN), (0x54, SIZE), (0x58, SIZE)): e.w32(room + off, v)
    caster, target = e.alloc(0x200), e.alloc(0x200)
    caster_path, target_path = e.alloc(0x100), e.alloc(0x100)
    e.w32(caster + 0x2c, caster_path); e.w32(target + 0x2c, target_path)
    case = {}
    subtile = {}                                     # path -> (x, y)
    e.hook(0x620bb0, lambda m: room, 1)
    e.hook(0x553540, lambda m: case["target"], 2)
    e.hook(0x6488c0, lambda m: subtile[m.arg(0)][0], 1)
    e.hook(0x648900, lambda m: subtile[m.arg(0)][1], 1)
    e.hook(0x648a00, lambda m: case["point"][0], 1)
    e.hook(0x648a10, lambda m: case["point"][1], 1)
    e.hook(0x540e60, lambda m: 0, 1)
    assert e.r32(0x732140) == 0                      # srvstfunc 0's slot is empty: a pass returns 1
    for f in read(path):
        i, los, kind, tx, ty, cx, cy, n = (int(v) for v in f[:8])
        grid = bytearray(SIZE * SIZE * 2)
        for k in range(n):
            x, y, bits = (int(v) for v in f[8 + 3 * k: 11 + 3 * k])
            at = ((y - ORIGIN) * SIZE + (x - ORIGIN)) * 2
            grid[at:at + 2] = bits.to_bytes(2, "little")
        e.mu.mem_write(words, bytes(grid))
        e.mu.mem_write(skill, b"\0" * 0x23c)
        e.mu.mem_write(skill + 5, b"\x01")           # InTown
        e.mu.mem_write(skill + 0x18f, bytes([los]))
        e.w32(caster, 0)                             # a player
        subtile.clear()
        subtile[caster_path] = (cx, cy)
        case["point"] = (tx, ty)
        case["target"] = 0
        if kind == 1:
            e.w32(target, 1); subtile[target_path] = (tx, ty); case["target"] = target
        elif kind == 2:
            e.w32(target, 2); e.w32(target_path + 0xc, tx); e.w32(target_path + 0x10, ty); case["target"] = target
        got = e.call(0x56f640, 0, 1, 1, ecx=game_unit, edx=caster)
        print(i, "|", int(got != 0))


def inc(cases_path, game_path):
    answers = {f[0]: f[2] for f in read(game_path)}
    print("// tools/emu/skill_sight.py inc: game.exe 1.14d's FUN_0056f640 on each case (see the script)")
    print("// {lineofsight, kind, tx, ty, cx, cy, started, n, {{x, y, bits}, ...}}")
    for f in read(cases_path):
        n = int(f[7])
        walls = ", ".join(f"{{ {f[8 + 3 * k]}, {f[9 + 3 * k]}, {f[10 + 3 * k]} }}" for k in range(n))
        print(f"{{ {f[1]}, {f[2]}, {f[3]}, {f[4]}, {f[5]}, {f[6]}, {answers[f[0]]}, {n}, {{ {walls} }} }},")


if __name__ == "__main__":
    mode = sys.argv[1] if len(sys.argv) > 1 else ""
    if mode == "gen": gen(int(sys.argv[2]) if len(sys.argv) > 2 else 600, int(sys.argv[3]) if len(sys.argv) > 3 else 20261220)
    elif mode == "game": game(sys.argv[2])
    elif mode == "inc": inc(sys.argv[2], sys.argv[3])
    else: sys.exit(__doc__)
