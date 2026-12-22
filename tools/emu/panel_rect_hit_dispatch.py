#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_00489060: Record mouse coordinates, hit-test panel rect, and dispatch if inside.

    cd tools/emu && .venv/bin/python panel_rect_hit_dispatch.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 00489060
"""

import argparse
import hashlib
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x00489060
HANDLER = 0x004873A0
G_LEFT = 0x007BCAA0
G_RIGHT = 0x007BCAA4
G_TOP = 0x007BCAA8
G_BOTTOM = 0x007BCAAC
G_LAST_X = 0x007BCA4C
G_LAST_Y = 0x007BCBD8
CALL_LIMIT = 20000

CLAIMS = (
    "right_inclusive",
    "bottom_exclusive",
    "left_exclusive",
    "top_exclusive",
    "skip_store_on_miss",
    "skip_dispatch_call",
)


def model(left, right, top, bottom, x, y, msg_ptr, defect=None):
    ok_l = (x > left) if defect == "left_exclusive" else (x >= left)
    ok_r = (x <= right) if defect == "right_inclusive" else (x < right)
    ok_t = (y > top) if defect == "top_exclusive" else (y >= top)
    ok_b = (y < bottom) if defect == "bottom_exclusive" else (y <= bottom)
    hit = ok_l and ok_r and ok_t and ok_b
    if not hit and defect == "skip_store_on_miss":
        stored = (0xDEAD, 0xBEEF)
    else:
        stored = (x, y)
    if hit:
        calls = () if defect == "skip_dispatch_call" else (msg_ptr,)
        return 1, stored, calls
    return 0, stored, ()


def fixed_cases(msg_ptr):
    return [
        (100, 200, 50, 150, 100, 50, msg_ptr),
        (100, 200, 50, 150, 199, 150, msg_ptr),
        (100, 200, 50, 150, 200, 100, msg_ptr),
        (100, 200, 50, 150, 99, 100, msg_ptr),
        (100, 200, 50, 150, 150, 49, msg_ptr),
        (100, 200, 50, 150, 150, 151, msg_ptr),
    ]


def gen_cases(count, seed, msg_ptr):
    rng = random.Random(seed)
    cases = list(fixed_cases(msg_ptr))
    for _ in range(count):
        left = rng.randint(0, 400)
        right = left + rng.randint(1, 200)
        top = rng.randint(0, 400)
        bottom = top + rng.randint(1, 200)
        x = rng.choice((left - 1, left, (left + right) // 2, right - 1, right)) & 0xFFFF
        y = rng.choice((top - 1, top, (top + bottom) // 2, bottom, bottom + 1)) & 0xFFFF
        cases.append((left, right, top, bottom, x, y, msg_ptr))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x489060)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    msg = machine.alloc(0x20)
    calls = []

    def hook_handler(e):
        calls.append(e.arg(0))
        return 0

    machine.hook(HANDLER, hook_handler, 1)

    cases = gen_cases(args.count, args.seed, msg)
    actuals = []
    for left, right, top, bottom, x, y, _m in cases:
        calls.clear()
        machine.w32(G_LEFT, left)
        machine.w32(G_RIGHT, right)
        machine.w32(G_TOP, top)
        machine.w32(G_BOTTOM, bottom)
        machine.w32(G_LAST_X, 0xDEAD)
        machine.w32(G_LAST_Y, 0xBEEF)
        machine.w32(msg + 0x0C, (x & 0xFFFF) | ((y & 0xFFFF) << 16))
        ret = machine.call(FUNC, msg, limit=CALL_LIMIT)
        actuals.append((ret, (machine.r32(G_LAST_X), machine.r32(G_LAST_Y)), tuple(calls)))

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
