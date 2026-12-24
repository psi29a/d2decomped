#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_006b1d80: D3D pitched 2D row-copy loop calling memcpy per row.

    cd tools/emu && .venv/bin/python d3d_copy_rows.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 006b1d80
"""

import argparse
import hashlib
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x006B1D80
MEMCPY = 0x006829C0
CALL_LIMIT = 20000

CLAIMS = (
    "run_on_zero_rows",
    "unsigned_rows_check",
    "off_by_one_rows",
    "wrong_dst_stride",
    "wrong_src_stride",
    "swap_dst_src_args",
)


def s32(v):
    v &= 0xFFFFFFFF
    return v - 0x100000000 if (v & 0x80000000) else v


def model(src, dst, row_bytes, rows, dst_pitch, defect=None):
    sr = s32(rows)
    if defect == "unsigned_rows_check" and sr < 0:
        return (("neg",),)
    if sr <= 0:
        if defect == "run_on_zero_rows" and sr == 0:
            return ((dst & 0xFFFFFFFF, src & 0xFFFFFFFF, row_bytes & 0xFFFFFFFF),)
        return ()
    n = (sr - 1) if defect == "off_by_one_rows" else sr
    events = []
    s = src & 0xFFFFFFFF
    d = dst & 0xFFFFFFFF
    for _ in range(n):
        if defect == "swap_dst_src_args":
            events.append((s, d, row_bytes & 0xFFFFFFFF))
        else:
            events.append((d, s, row_bytes & 0xFFFFFFFF))
        d = (d + (row_bytes if defect == "wrong_dst_stride" else dst_pitch)) & 0xFFFFFFFF
        s = (s + (dst_pitch if defect == "wrong_src_stride" else row_bytes)) & 0xFFFFFFFF
    return tuple(events)


def fixed_cases():
    return [
        (0x1000, 0x2000, 16, 0, 32),
        (0x1000, 0x2000, 16, 0xFFFFFFFF, 32),
        (0x1000, 0x2000, 16, 1, 32),
        (0x1000, 0x2000, 12, 3, 24),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    for _ in range(count):
        cases.append((
            rng.getrandbits(32),
            rng.getrandbits(32),
            rng.randint(1, 128),
            rng.choice((-3, -1, 0, 1, 2, 3, 4, 5)) & 0xFFFFFFFF,
            rng.randint(1, 256),
        ))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x6B1D80)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    state = {"events": []}

    def on_memcpy(e):
        state["events"].append((e.arg(0), e.arg(1), e.arg(2)))
        return e.arg(0)

    machine.hook(MEMCPY, on_memcpy, 0)

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for src, dst, row_bytes, rows, dst_pitch in cases:
        state["events"].clear()
        machine.call(
            FUNC, row_bytes & 0xFFFFFFFF, rows & 0xFFFFFFFF, dst_pitch & 0xFFFFFFFF, 0,
            ecx=src & 0xFFFFFFFF, edx=dst & 0xFFFFFFFF, limit=CALL_LIMIT,
        )
        actuals.append(tuple(state["events"]))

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
