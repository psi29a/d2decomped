#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_005094b0: Set Glide grColorCombine state with caching in DAT_0087efd8.

    cd tools/emu && .venv/bin/python glide_color_combine_set.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 005094b0
"""

import argparse
import hashlib
import random
import sys
from pathlib import Path

import emu

if not __debug__:
    sys.exit("glide_color_combine_set.py requires assertions; do not use python -O")

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x005094B0
G_COMBINE_FN = 0x0087EB2C
G_CACHE = 0x0087EFD8
CALL_LIMIT = 20000

CLAIMS = (
    "mode1_wrong_third_arg",
    "ignore_cache",
    "swap_mode1_mode2",
    "mode1_wrong_func",
    "mode2_wrong_local",
    "dont_update_cache_on_other",
)


def fixed_cases():
    return [
        (0, 0),
        (0, 1),
        (0, 2),
        (0, 3),
        (1, 1),
        (1, 2),
        (2, 1),
        (2, 2),
        (3, 3),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    return [
        (rng.choice((0, 1, 2, 3, 99)), rng.choice((0, 1, 2, 3, 99)))
        for _ in range(count)
    ]


def model(prev, mode, defect=None):
    prev &= 0xFFFFFFFF
    mode &= 0xFFFFFFFF
    if defect != "ignore_cache":
        if prev != 0 and prev == mode:
            return (prev, ())

    calls = []
    if mode == 1:
        if defect == "swap_mode1_mode2":
            calls.append((1, 0, 1, 2, 0))
        elif defect == "mode1_wrong_func":
            calls.append((2, 1, 0, 1, 0))
        elif defect == "mode1_wrong_third_arg":
            calls.append((3, 1, 1, 1, 0))
        else:
            calls.append((3, 1, 0, 1, 0))
        new_cache = mode
    elif mode == 2:
        if defect == "swap_mode1_mode2":
            calls.append((3, 1, 0, 1, 0))
        elif defect == "mode2_wrong_local":
            calls.append((1, 0, 1, 1, 0))
        else:
            calls.append((1, 0, 1, 2, 0))
        new_cache = mode
    else:
        new_cache = prev if defect == "dont_update_cache_on_other" else mode
    return (new_cache, tuple(calls))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x5094B0)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    stub = machine.alloc(16)
    machine.w32(G_COMBINE_FN, stub)
    calls = []

    def on_combine(e):
        calls.append((e.arg(0), e.arg(1), e.arg(2), e.arg(3), e.arg(4)))
        return 0

    machine.hook(stub, on_combine, 5)

    cases = fixed_cases() + gen_cases(args.count, args.seed)
    actuals = []
    for prev, mode in cases:
        calls.clear()
        machine.w32(G_CACHE, prev)
        machine.call(FUNC, ecx=mode, limit=CALL_LIMIT)
        actuals.append((machine.r32(G_CACHE), tuple(calls)))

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
