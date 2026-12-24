#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_0050a0c0: Free Glide close-time buffers DAT_0087f0c8 and DAT_0087f0cc.

    cd tools/emu && .venv/bin/python glide_close_buffers_free.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 0050a0c0
"""

import argparse
import hashlib
import random
import sys
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

import emu

if not __debug__:
    sys.exit("glide_close_buffers_free.py requires assertions; do not use python -O")

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x0050A0C0
FOG_FREE = 0x0040B3C0
SRC_FILE = 0x006DD4F8
BUF1_ADDR = 0x0087F0C8
BUF2_ADDR = 0x0087F0CC
CALL_LIMIT = 20000

CLAIMS = (
    "free_null_first",
    "free_null_second",
    "wrong_first_line",
    "wrong_second_line",
    "skip_clear_first",
    "skip_clear_second",
)


def model(p1, p2, defect=None):
    calls = []
    out1, out2 = p1, p2
    if p1 != 0 or defect == "free_null_first":
        l1 = 0x75 if defect == "wrong_first_line" else 0x74
        calls.append((p1, SRC_FILE, l1, 0))
        if defect != "skip_clear_first":
            out1 = 0
    if p2 != 0 or defect == "free_null_second":
        l2 = 0x7B if defect == "wrong_second_line" else 0x7A
        calls.append((p2, SRC_FILE, l2, 0))
        if defect != "skip_clear_second":
            out2 = 0
    return (tuple(calls), out1, out2)


def fixed_cases():
    return [
        (0, 0),
        (0x11110000, 0),
        (0, 0x22220000),
        (0x33330000, 0x44440000),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    for _ in range(count):
        p1 = 0 if rng.random() < 0.4 else rng.randint(1, 0xFFFFFFFF)
        p2 = 0 if rng.random() < 0.4 else rng.randint(1, 0xFFFFFFFF)
        cases.append((p1, p2))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x50A0C0)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    state = {"calls": []}

    def h_free(e):
        ecx = e.mu.reg_read(UC_X86_REG_ECX)
        edx = e.mu.reg_read(UC_X86_REG_EDX)
        state["calls"].append((ecx, edx, e.arg(0), e.arg(1)))
        return 0

    machine.hook(FOG_FREE, h_free, 2)

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for p1, p2 in cases:
        state["calls"] = []
        machine.w32(BUF1_ADDR, p1)
        machine.w32(BUF2_ADDR, p2)
        machine.call(FUNC, limit=CALL_LIMIT)
        actuals.append((
            tuple(state["calls"]),
            machine.r32(BUF1_ADDR),
            machine.r32(BUF2_ADDR),
        ))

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
