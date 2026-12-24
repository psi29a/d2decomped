#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_004a6690: Hit-test control-panel skill button ((W/2+163, W/2+197) x (H-42, H-8)).

    cd tools/emu && .venv/bin/python char_panel_skill_btn_hit.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 004a6690
"""

import argparse
import hashlib
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x004A6690
GET_MOUSE_X = 0x00468730
GET_MOUSE_Y = 0x00468740
DAT_W = 0x0071146C
DAT_H = 0x00711470
CALL_LIMIT = 20000

CLAIMS = (
    "inclusive_x_min",
    "inclusive_x_max",
    "inclusive_y_min",
    "inclusive_y_max",
    "wrong_x_min_offset",
    "wrong_y_max_offset",
)


def model(w, h, mx, my, defect=None):
    hw = int(w / 2)
    x0 = hw + (0xA4 if defect == "wrong_x_min_offset" else 0xA3)
    x1 = hw + 0xC5
    y0 = h - 0x2A
    y1 = h - (7 if defect == "wrong_y_max_offset" else 8)
    ok_x0 = (mx >= x0) if defect == "inclusive_x_min" else (mx > x0)
    ok_x1 = (mx <= x1) if defect == "inclusive_x_max" else (mx < x1)
    ok_y0 = (my >= y0) if defect == "inclusive_y_min" else (my > y0)
    ok_y1 = (my <= y1) if defect == "inclusive_y_max" else (my < y1)
    return 1 if (ok_x0 and ok_x1 and ok_y0 and ok_y1) else 0


def fixed_cases():
    # w=800 -> hw=400, x in (563, 597); h=600 -> y in (558, 592)
    return [
        (800, 600, 580, 575),
        (800, 600, 563, 575),
        (800, 600, 564, 575),
        (800, 600, 596, 575),
        (800, 600, 597, 575),
        (800, 600, 580, 558),
        (800, 600, 580, 559),
        (800, 600, 580, 591),
        (800, 600, 580, 592),
        (640, 480, 500, 450),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    for _ in range(count):
        w = rng.choice((640, 800, 1024))
        h = rng.choice((480, 600, 768))
        hw = w // 2
        mx = rng.randint(hw + 150, hw + 210)
        my = rng.randint(h - 55, h)
        cases.append((w, h, mx, my))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x4A6690)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    state = {"mx": 0, "my": 0}
    machine.hook(GET_MOUSE_X, lambda e: state["mx"] & 0xFFFFFFFF, 0)
    machine.hook(GET_MOUSE_Y, lambda e: state["my"] & 0xFFFFFFFF, 0)

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for w, h, mx, my in cases:
        machine.w32(DAT_W, w)
        machine.w32(DAT_H, h)
        state["mx"] = mx
        state["my"] = my
        actuals.append(machine.call(FUNC, limit=CALL_LIMIT))

    for idx, (c, act) in enumerate(zip(cases, actuals, strict=True)):
        exp = model(*c)
        assert act == exp, f"case {idx} {c} mismatch: actual={act} expected={exp}"

    if args.mutation_check:
        for defect in CLAIMS:
            caught = any(act != model(*c, defect=defect) for c, act in zip(cases, actuals, strict=True))
            assert caught, f"mutation not caught: {defect}"

    print(
        f"OK: {len(cases)} cases, {len(CLAIMS)} mutations"
        if args.mutation_check
        else f"OK: {len(cases)} cases"
    )


if __name__ == "__main__":
    main()
