#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_0057e350: Overflow-guarded signed fixed-point multiply-and-arithmetic-shift.

    cd tools/emu && .venv/bin/python fixed_point_mul_shift.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 0057e350
"""

import argparse
import hashlib
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x0057E350
CALL_LIMIT = 20000

CLAIMS = (
    "allow_shift_zero",
    "allow_shift_32",
    "always_mul_first",
    "always_shift_first",
    "unsigned_shift_right",
    "unsigned_thresh_cmp",
)


def s32(v):
    v &= 0xFFFFFFFF
    return v - 0x100000000 if v & 0x80000000 else v


def sar32(v, cnt):
    return (s32(v) >> (cnt & 31)) & 0xFFFFFFFF


def shr32(v, cnt):
    return ((v & 0xFFFFFFFF) >> (cnt & 31)) & 0xFFFFFFFF


def model(a, b, shift, defect=None):
    a &= 0xFFFFFFFF
    b &= 0xFFFFFFFF
    shift &= 0xFFFFFFFF

    if defect == "allow_shift_zero":
        in_range = shift <= 31
    elif defect == "allow_shift_32":
        in_range = 1 <= shift <= 32
    else:
        in_range = ((shift - 1) & 0xFFFFFFFF) <= 0x1E

    if not in_range:
        return a

    sh = shr32 if defect == "unsigned_shift_right" else sar32
    t = (sh(b, shift) + shift) & 0xFFFFFFFF
    thresh = sh(0x7FFFFFFF, t)

    if defect == "always_mul_first":
        shift_first = False
    elif defect == "always_shift_first":
        shift_first = True
    elif defect == "unsigned_thresh_cmp":
        shift_first = a > thresh
    else:
        shift_first = s32(a) > s32(thresh)

    if shift_first:
        return (s32(sh(a, shift)) * s32(b)) & 0xFFFFFFFF
    prod = (s32(a) * s32(b)) & 0xFFFFFFFF
    return sh(prod, shift)


def fixed_cases():
    return [
        (0x12345678, 0x00000005, 0),
        (0x12345678, 0x00000005, 32),
        (0x12345678, 0x00000005, 0xFFFFFFFF),
        (0x00100000, 0x00000100, 8),
        (0x70000000, 0x00000100, 8),
        (0xFFFFFF00, 0x00000010, 4),
        (0x80000001, 0x00000003, 1),
        (0x00010000, 0xFFFFFE00, 4),
        (0x00001234, 0x00005678, 16),
        (0x7FFFFFFF, 0x00000002, 1),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    for _ in range(count):
        a = rng.choice((0, 1, 0x7FFFFFFF, 0x80000000, 0xFFFFFFFF, rng.getrandbits(32)))
        b = rng.choice((0, 1, 0x100, 0x7FFFFFFF, 0x80000000, 0xFFFFFFFF, rng.getrandbits(32)))
        sh = rng.choice((0, 1, 4, 8, 16, 31, 32, 33, rng.randint(1, 31)))
        cases.append((a, b, sh))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x57E350)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    cases = gen_cases(args.count, args.seed)
    actuals = []
    for a, b, sh in cases:
        eax = machine.call(FUNC, sh, ecx=a, edx=b, limit=CALL_LIMIT)
        actuals.append(eax & 0xFFFFFFFF)

    for idx, (c, act) in enumerate(zip(cases, actuals, strict=True)):
        exp = model(*c)
        assert act == exp, f"case {idx} mismatch: c={tuple(hex(x) for x in c)} actual={hex(act)} expected={hex(exp)}"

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
