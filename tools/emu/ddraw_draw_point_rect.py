#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_006b7f20: Draw a filled square around a 2D point via SetRect and DDraw FUN_006b77b0.

    cd tools/emu && .venv/bin/python ddraw_draw_point_rect.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 006b7f20
"""

import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x006B7F20
IAT_SET_RECT = 0x006CC498
FN_DRAW_RECT = 0x006B77B0
CALL_LIMIT = 20000

CLAIMS = (
    "dont_skip_zero_size",
    "wrong_radius_no_minus1",
    "wrong_right_no_plus1",
    "wrong_bottom_no_plus1",
    "wrong_blend_mode_arg",
    "swap_x_and_y",
)


def fixed_cases():
    return [
        (100, 200, 0, 0xFF),
        (100, 200, 1, 0x12),
        (100, 200, 3, 0x34),
        (-10, 50, 5, 0x7F),
        (0, 0, 255, 0xAB),
        (320, 240, 0x100, 0x01),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    return [
        (rng.randint(-500, 1000), rng.randint(-500, 1000), rng.choice((0, rng.randint(1, 50))), rng.getrandbits(32))
        for _ in range(count)
    ]


def model(x, y, size, color, defect=None):
    dl = size & 0xFF
    if dl == 0 and defect != "dont_skip_zero_size":
        return ()
    if defect == "swap_x_and_y":
        x, y = y, x
    r = dl if defect == "wrong_radius_no_minus1" else ((dl - 1) & 0xFF)
    left = (x - r) & 0xFFFFFFFF
    top = (y - r) & 0xFFFFFFFF
    right = (x + r + (0 if defect == "wrong_right_no_plus1" else 1)) & 0xFFFFFFFF
    bottom = (y + r + (0 if defect == "wrong_bottom_no_plus1" else 1)) & 0xFFFFFFFF
    blend = 4 if defect == "wrong_blend_mode_arg" else 5
    return ((left, top, right, bottom, color & 0xFFFFFFFF, blend),)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x6B7F20)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    pt = machine.alloc(0x10)
    calls = []

    def h_setrect(e):
        rc = e.arg(0)
        e.w32(rc, e.arg(1))
        e.w32(rc + 4, e.arg(2))
        e.w32(rc + 8, e.arg(3))
        e.w32(rc + 12, e.arg(4))
        return 1, 5

    def h_draw(e):
        calls.append((
            e.mu.reg_read(UC_X86_REG_ECX),
            e.mu.reg_read(UC_X86_REG_EDX),
            e.arg(0),
            e.arg(1),
            e.arg(2),
            e.arg(3),
        ))
        return 0

    machine.slots[machine.r32(IAT_SET_RECT)] = ("SetRect", h_setrect)
    machine.hook(FN_DRAW_RECT, h_draw, 4)

    cases = fixed_cases() + gen_cases(args.count, args.seed)
    actuals = []
    for x, y, size, color in cases:
        calls.clear()
        machine.w32(pt, x)
        machine.w32(pt + 4, y)
        machine.call(FUNC, color, ecx=pt, edx=size, limit=CALL_LIMIT)
        actuals.append(tuple(calls))

    for idx, (c, act) in enumerate(zip(cases, actuals, strict=True)):
        exp = model(*c)
        assert act == exp, f"case {idx} mismatch: actual={act} expected={exp}"

    print(f"OK: {len(cases)} cases")
    if args.mutation_check:
        for defect in CLAIMS:
            caught = any(
                act != model(*c, defect=defect)
                for c, act in zip(cases, actuals, strict=True)
            )
            assert caught, f"mutation not caught: {defect}"
        print(f"MUTATION-CHECK OK: {len(CLAIMS)}/{len(CLAIMS)} caught")


if __name__ == "__main__":
    main()
