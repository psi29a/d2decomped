#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_0063a710: Test whether state_id is set in the DAT_00744304+0x148 state bitset.

    cd tools/emu && .venv/bin/python state_mask_148_test.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 0063a710
"""

import argparse
import hashlib
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x0063A710
G_DATA_TABLES = 0x00744304
LIMIT_OFF = 0xC4
BITSET_OFF = 0x148
NUM_WORDS = 8
CALL_LIMIT = 20000

CLAIMS = (
    "skip_negative_check",
    "off_by_one_upper_bound",
    "wrong_word_shift",
    "wrong_bit_mask",
    "return_bool_instead_of_masked_bit",
    "invert_result",
)


def s32(v):
    v &= 0xFFFFFFFF
    return v - 0x100000000 if (v & 0x80000000) else v


def model(state_id, limit_val, words, defect=None):
    sid = s32(state_id)
    lim = s32(limit_val)
    if defect != "skip_negative_check" and sid < 0:
        return 0
    in_bounds = (sid <= lim) if defect == "off_by_one_upper_bound" else (sid < lim)
    if not in_bounds:
        return 0
    w_idx = (sid >> 4) if defect == "wrong_word_shift" else (sid >> 5)
    b_idx = (sid & 0x0F) if defect == "wrong_bit_mask" else (sid & 0x1F)
    word = words[w_idx % len(words)] if (0 <= w_idx < len(words) or defect == "skip_negative_check") else 0
    masked = word & (1 << b_idx)
    if defect == "return_bool_instead_of_masked_bit":
        return 1 if masked != 0 else 0
    if defect == "invert_result":
        return 0 if masked != 0 else (1 << b_idx)
    return masked


def fixed_cases():
    w = (0x00000001, 0x00010000, 0x80000000, 0xFFFFFFFF, 0, 0, 0, 0xFFFFFFFF)
    return [
        (-1, 128, w),
        (0, 128, w),
        (1, 128, w),
        (32 + 16, 128, w),
        (64 + 31, 128, w),
        (128, 128, w),
        (100, 100, (0xFFFFFFFF,) * NUM_WORDS),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    for _ in range(count):
        words = tuple(rng.getrandbits(32) for _ in range(NUM_WORDS))
        lim = rng.choice((0, 32, 64, 128, 180, 255))
        sid = rng.choice((-5, -1, 0, 1, 16, 31, 32, 48, lim - 1, lim, lim + 1, rng.randint(0, 255)))
        cases.append((sid, lim, words))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x63A710)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    tables = machine.alloc(0x200)
    bitset = machine.alloc((NUM_WORDS + 2) * 4)
    machine.w32(G_DATA_TABLES, tables)
    tables_view = machine.view("data_tables", tables)
    tables_view.state_bitset = bitset

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for sid, lim, words in cases:
        tables_view.state_count = lim
        for i, val in enumerate(words):
            machine.w32(bitset + i * 4, val)
        eax = machine.call(FUNC, sid & 0xFFFFFFFF, limit=CALL_LIMIT)
        actuals.append(eax & 0xFFFFFFFF)

    for idx, (c, act) in enumerate(zip(cases, actuals, strict=True)):
        exp = model(*c)
        assert act == exp, f"case {idx} mismatch: actual={act:#x} expected={exp:#x}"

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
