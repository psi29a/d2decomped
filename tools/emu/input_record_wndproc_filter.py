#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_004514b0: Filter Win32 window messages and forward recorded ones to input_record_push.

    cd tools/emu && .venv/bin/python input_record_wndproc_filter.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 004514b0
"""

import argparse
import hashlib
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x004514B0
G_RECORDING = 0x007A2780
FN_PUSH = 0x00451450
CALL_LIMIT = 20000

RECORDED_MSGS = frozenset((0x10, 0x100, 0x101, 0x102, 0x111, 0x200, 0x201, 0x202, 0x204, 0x205))

CLAIMS = (
    "ignore_record_flag",
    "accept_0x203_lbuttondblclk",
    "drop_0x111_wm_command",
    "drop_0x10_wm_close",
    "swap_wparam_lparam",
    "always_record_when_enabled",
)


def fixed_cases():
    return [
        (0, 0x100, 0x11, 0x22),
        (1, 0x0F, 0x11, 0x22),
        (1, 0x10, 0x11, 0x22),
        (1, 0x11, 0x11, 0x22),
        (1, 0x100, 0x33, 0x44),
        (1, 0x101, 0x33, 0x44),
        (1, 0x102, 0x33, 0x44),
        (1, 0x103, 0x33, 0x44),
        (1, 0x111, 0x55, 0x66),
        (1, 0x1FF, 0x55, 0x66),
        (1, 0x200, 0x77, 0x88),
        (1, 0x201, 0x77, 0x88),
        (1, 0x202, 0x77, 0x88),
        (1, 0x203, 0x77, 0x88),
        (1, 0x204, 0x77, 0x88),
        (1, 0x205, 0x77, 0x88),
        (1, 0x206, 0x77, 0x88),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    pool = (
        0x00, 0x10, 0x11, 0x100, 0x101, 0x102, 0x104, 0x111,
        0x200, 0x201, 0x202, 0x203, 0x204, 0x205, 0x206,
    )
    return [
        (rng.choice((0, 1, 2)), rng.choice(pool), rng.getrandbits(32), rng.getrandbits(32))
        for _ in range(count)
    ]


def model(rec, msg, wparam, lparam, defect=None):
    wparam &= 0xFFFFFFFF
    lparam &= 0xFFFFFFFF
    if defect != "ignore_record_flag" and rec == 0:
        return ()
    allowed = set(RECORDED_MSGS)
    if defect == "accept_0x203_lbuttondblclk":
        allowed.add(0x203)
    elif defect == "drop_0x111_wm_command":
        allowed.discard(0x111)
    elif defect == "drop_0x10_wm_close":
        allowed.discard(0x10)
    if defect == "always_record_when_enabled" or msg in allowed:
        if defect == "swap_wparam_lparam":
            return ((msg, lparam, wparam),)
        return ((msg, wparam, lparam),)
    return ()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x4514B0)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    calls = []

    def h_push(e):
        calls.append((e.arg(0), e.arg(1), e.arg(2)))
        return 0

    machine.hook(FN_PUSH, h_push, 3)

    cases = fixed_cases() + gen_cases(args.count, args.seed)
    actuals = []
    for rec, msg, wparam, lparam in cases:
        calls.clear()
        machine.w32(G_RECORDING, rec)
        machine.call(FUNC, lparam, ecx=msg, edx=wparam, limit=CALL_LIMIT)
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
