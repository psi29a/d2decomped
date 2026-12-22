#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_0047f190: Hit-test (x, y) against the HUD mini-panel row rectangle.

    cd tools/emu && .venv/bin/python hud_mini_panel_hit_test.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 0047f190
"""

import argparse
import hashlib
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x0047F190
G_WIDTH = 0x0071146C
G_HEIGHT = 0x00711470
CALL_LIMIT = 20000

CLAIMS = (
    "inclusive_left_edge",
    "inclusive_right_edge",
    "inclusive_bottom_edge",
    "inclusive_top_edge",
    "floor_div_negative_width",
    "wrong_right_offset",
)


def s32(v):
    v &= 0xFFFFFFFF
    return v - 0x100000000 if v >= 0x80000000 else v


def model(w, h, x, y, defect=None):
    sw, sh, sx, sy = s32(w), s32(h), s32(x), s32(y)
    if defect == "floor_div_negative_width":
        half_w = sw >> 1
    else:
        half_w = int(sw / 2)
    left = s32(half_w - 0x4A)
    right = s32(half_w + (0x48 if defect == "wrong_right_offset" else 0x47))
    bot = s32(sh - 0x32)
    top = s32(sh - 0x45)

    ok_l = (sx >= left) if defect == "inclusive_left_edge" else (sx > left)
    ok_r = (sx <= right) if defect == "inclusive_right_edge" else (sx < right)
    ok_b = (sy <= bot) if defect == "inclusive_bottom_edge" else (sy < bot)
    ok_t = (sy >= top) if defect == "inclusive_top_edge" else (sy > top)
    return 1 if (ok_l and ok_r and ok_b and ok_t) else 0


def fixed_cases():
    return [
        (800, 600, 400, 540),
        (800, 600, 326, 540),
        (800, 600, 327, 540),
        (800, 600, 471, 540),
        (800, 600, 470, 540),
        (800, 600, 400, 550),
        (800, 600, 400, 531),
        (640, 480, 320, 420),
        (-1, 600, 0x46, 540),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    for _ in range(count):
        w = rng.choice((640, 800, 1024, -1, -3, rng.randint(-1000, 2000)))
        h = rng.choice((480, 600, 768, rng.randint(-1000, 2000)))
        hw = int(w / 2)
        x = hw + rng.randint(-0x55, 0x55)
        y = h + rng.randint(-0x50, -0x28)
        cases.append((w, h, x, y))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x47F190)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for w, h, x, y in cases:
        machine.w32(G_WIDTH, w & 0xFFFFFFFF)
        machine.w32(G_HEIGHT, h & 0xFFFFFFFF)
        eax = machine.call(FUNC, ecx=(x & 0xFFFFFFFF), edx=(y & 0xFFFFFFFF), limit=CALL_LIMIT)
        actuals.append(eax & 0xFFFFFFFF)

    for idx, (c, act) in enumerate(zip(cases, actuals, strict=True)):
        exp = model(*c)
        assert act == exp, f"case {idx} mismatch: actual={act} expected={exp}"

    if args.mutation_check:
        for defect in CLAIMS:
            caught = any(
                act != model(*c, defect=defect)
                for c, act in zip(cases, actuals, strict=True)
            )
            assert caught, f"mutation not caught: {defect}"

    print(
        f"OK: {len(cases)} cases, {len(CLAIMS)} mutations"
        if args.mutation_check
        else f"OK: {len(cases)} cases"
    )


if __name__ == "__main__":
    main()
