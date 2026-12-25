# SPDX-License-Identifier: GPL-3.0-or-later
"""Check client do 2 (blood), FUN_004d33e0, against stock game.exe 1.14d: in view or taken off.

Run (from tools/emu, the build dir's tests/test_client_blood_view built):
    uv run python client_blood_view.py gen 3000 1 > cases.tsv
    uv run python client_blood_view.py game cases.tsv > g.txt && ../../build/tests/test_client_blood_view cases.tsv | diff g.txt -
    ../../build/tests/test_client_blood_view cases.tsv > d.txt; uv run python client_blood_view.py --mutation-check cases.tsv d.txt
FUN_004d33e0 runs for real with its view reads (FUN_0045afc0 / FUN_0045afd0, the screen's 0x7a5220 / 0x7a521c) and its
unit-reading callees (FUN_00620650 / FUN_006206b0, the range setter 0x64a330); the end test FUN_006217c0, the assert
helpers and the two outcomes are hooked: the step FUN_004d30c0 ("in", its range then 0x80) and FUN_004d2d70 ("out").
A case: `id left top width height sx sy`, the spot in act subtiles: client px (sx - sy) 16, (sx + sy) 8 (FUN_00643260).
--mutation-check feeds game.exe a view one pixel off on each side: d2d's answers (d.txt) must then differ.
"""
import random
import sys

import emu

VIEW_X, VIEW_SHIFT, VIEW_Y, VIEW_W, VIEW_H = 0x7A520C, 0x7A5214, 0x7A5208, 0x7A5220, 0x7A521C
MUTATIONS = {"left": (1, 0, 0, 0), "top": (0, 1, 0, 0), "width": (0, 0, 1, 0), "height": (0, 0, 0, 1)}


def gen(count, seed):
    """Cases whose spots lie on and about each edge of a random screen."""
    rng = random.Random(seed)
    lines = []
    for n in range(count):
        width, height = rng.choice(((800, 560), (640, 440), (rng.randint(1, 900), rng.randint(1, 700))))
        left, top = rng.randint(-2000, 2000), rng.randint(-2000, 2000)
        want_x = left + rng.choice((0, 0, width, width, rng.randint(-5, width + 5)))
        want_y = top + rng.choice((0, 0, height + 0x40, height + 0x40, rng.randint(-5, height + 0x45)))
        want_x += rng.randint(-2, 2) * rng.choice((0, 1, 16))
        want_y += rng.randint(-2, 2) * rng.choice((0, 1, 8))
        sy = round((want_y / 8 - want_x / 16) / 2)
        sx = round(want_y / 8 - sy)
        lines.append(f"{n} {left} {top} {width} {height} {sx} {sy}")
    return lines


def game(lines, bump=(0, 0, 0, 0)):
    """game.exe's verdict for each case, `id in|out` (a view bumped by `bump`: left, top, width, height)."""
    e = emu.Emu()
    e.hook(0x408A60, emu.Emu.fatal, 0)
    e.hook(0x6217C0, lambda e: 0, 1)           # FUN_006217c0: not at its end
    e.hook(0x464810, lambda e: 0, 0)
    e.hook(0x648690, lambda e: 0, 3)
    seen = []
    e.hook(0x4D30C0, lambda e: seen.append("in") or 0, 1)   # the normal client missile step
    e.hook(0x4D2D70, lambda e: seen.append("out") or 0, 1)  # the end with no hit
    out = []
    unit, data, path = e.alloc(0x100), e.alloc(0x100), e.alloc(0x40)
    e.w32(unit, 3)
    e.w32(unit + 0x14, data)
    e.w32(unit + 0x2C, path)
    for line in lines:
        ident, left, top, width, height, sx, sy = line.split()
        left, top, width, height, sx, sy = (int(v) for v in (left, top, width, height, sx, sy))
        e.w32(VIEW_X, left + bump[0])
        e.w32(VIEW_SHIFT, 0)
        e.w32(VIEW_Y, top + bump[1] + 8)       # FUN_0045afd0: +0x7a5208 - 8
        e.w32(VIEW_W, width + bump[2])
        e.w32(VIEW_H, height + bump[3])
        e.w32(path + 8, (sx - sy) * 16)
        e.w32(path + 0xC, (sx + sy) * 8)
        seen.clear()
        e.mu.mem_write(data + 0x10, b"\x00\x00")
        e.call(0x4D33E0, ecx=unit)
        assert len(seen) == 1, (line, seen)
        if seen[0] == "in":
            assert e.r16(data + 0x10) == 0x80, line   # range put to 0x80 before the step
        out.append(f"{ident} {seen[0]}")
    return out


def main():
    """gen N seed | game CASES | --mutation-check CASES D2D_OUTPUT."""
    args = sys.argv[1:]
    if len(args) == 3 and args[0] == "gen":
        print("\n".join(gen(int(args[1]), int(args[2]))))
    elif len(args) == 2 and args[0] == "game":
        lines = open(args[1]).read().split("\n")[:-1]
        base = game(lines)
        assert {"in", "out"} <= {v.split()[1] for v in base}
        print("\n".join(base))
    elif len(args) == 3 and args[0] == "--mutation-check":
        lines = open(args[1]).read().split("\n")[:-1]
        ours = open(args[2]).read().split("\n")[:-1]
        assert game(lines) == ours, "game.exe and d2d differ"
        for name, bump in MUTATIONS.items():
            assert game(lines, bump) != ours, f"mutation {name} not caught"
            print(f"mutation {name}: caught")
        print(f"ok: {len(lines)} client blood view cases")
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()
