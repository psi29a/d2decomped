#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_006b96c0: Fill the 256x256 Direct3D (a * b) // 255 table at 0x00971740.

    cd tools/emu && .venv/bin/python d3d_mul255_table_init.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 006b96c0
"""

import argparse
import hashlib
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x006B96C0
G_TABLE = 0x00971740
TABLE_SIZE = 256 * 256
CALL_LIMIT = 5_000_000

CLAIMS = (
    "divide_by_256",
    "round_half_up",
    "skip_last_row",
    "skip_last_col",
    "off_by_one_diagonal",
    "clamp_max_254",
)


def fixed_cases():
    return [
        (0, 0),
        (0, 255),
        (255, 0),
        (1, 255),
        (128, 128),
        (255, 255),
        (255, 254),
        (17, 239),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    return [(rng.randint(0, 255), rng.randint(0, 255)) for _ in range(count)]


def model(row, col, defect=None):
    if defect == "skip_last_row" and row == 255:
        return 0xAA
    if defect == "skip_last_col" and col == 255:
        return 0xAA
    prod = row * col
    if defect == "divide_by_256":
        val = prod >> 8
    elif defect == "round_half_up":
        val = (prod + 127) // 255
    else:
        val = prod // 255
    if defect == "off_by_one_diagonal" and row == col and row > 0:
        val = (val + 1) & 0xFF
    if defect == "clamp_max_254" and val == 255:
        val = 254
    return val & 0xFF


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x6B96C0)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    machine.mu.mem_write(G_TABLE, bytes([0xAA]) * TABLE_SIZE)
    machine.call(FUNC, limit=CALL_LIMIT)
    table = machine.read(G_TABLE, TABLE_SIZE)

    cases = fixed_cases() + gen_cases(args.count, args.seed)
    actuals = [table[row * 256 + col] for row, col in cases]

    for idx, (c, act) in enumerate(zip(cases, actuals, strict=True)):
        exp = model(*c)
        assert act == exp, f"case {idx} {c} mismatch: actual={act} expected={exp}"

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
