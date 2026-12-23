#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_006c82d0: Clear GDI state 0x98a168 and set width 0x98a16c for mode index ECX.

    cd tools/emu && .venv/bin/python gdi_resolution_width_set.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 006c82d0
"""

import argparse
import hashlib
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x006C82D0
DAT_FLAG = 0x0098A168
DAT_WIDTH = 0x0098A16C
CALL_LIMIT = 20000

CLAIMS = (
    "skip_zero_98a168",
    "wrong_mode0_width",
    "wrong_mode3_width",
    "wrong_default_width",
    "wrong_mode3_index",
    "return_nonzero",
)


def model(mode, init_flag, defect=None):
    mode &= 0xFFFFFFFF
    flag_out = (init_flag & 0xFFFFFFFF) if defect == "skip_zero_98a168" else 0
    mode3_idx = 2 if defect == "wrong_mode3_index" else 3
    if mode == 0:
        width = 0x320 if defect == "wrong_mode0_width" else 0x280
    elif mode == mode3_idx:
        width = 0x320 if defect == "wrong_mode3_width" else 0x540
    else:
        width = 0x280 if defect == "wrong_default_width" else 0x320
    ret = 1 if defect == "return_nonzero" else 0
    return (ret, flag_out, width)


def fixed_cases():
    return [
        (0, 0x11111111),
        (1, 0x22222222),
        (2, 0x33333333),
        (3, 0x44444444),
        (4, 0x55555555),
        (0xFFFFFFFF, 1),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    for _ in range(count):
        mode = rng.choice((0, 1, 2, 3, 4, rng.getrandbits(32)))
        cases.append((mode, rng.getrandbits(32)))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x6C82D0)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    cases = gen_cases(args.count, args.seed)
    actuals = []
    for mode, init_flag in cases:
        machine.w32(DAT_FLAG, init_flag)
        machine.w32(DAT_WIDTH, 0xDEADBEEF)
        ret = machine.call(FUNC, ecx=mode, limit=CALL_LIMIT) & 0xFFFFFFFF
        actuals.append((ret, machine.r32(DAT_FLAG), machine.r32(DAT_WIDTH)))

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
