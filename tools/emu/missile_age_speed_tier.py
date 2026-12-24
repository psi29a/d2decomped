#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_004cd2d0: Map signed missile age in EAX to a 5-tier step count.

    cd tools/emu && .venv/bin/python missile_age_speed_tier.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 004cd2d0
"""

import argparse
import hashlib
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x004CD2D0
CALL_LIMIT = 20000

CLAIMS = (
    "inclusive_150",
    "inclusive_200",
    "inclusive_225",
    "inclusive_375",
    "unsigned_compare",
    "wrong_top_tier_val",
)


def s32(v):
    v &= 0xFFFFFFFF
    return v - 0x100000000 if v >= 0x80000000 else v


def model(age, defect=None):
    val = (age & 0xFFFFFFFF) if defect == "unsigned_compare" else s32(age)
    if (val <= 150) if defect == "inclusive_150" else (val < 150):
        return 20
    if (val <= 200) if defect == "inclusive_200" else (val < 200):
        return 15
    if (val <= 225) if defect == "inclusive_225" else (val < 225):
        return 10
    if (val <= 375) if defect == "inclusive_375" else (val < 375):
        return 5
    return 24 if defect == "wrong_top_tier_val" else 25


def fixed_cases():
    return [
        -100,
        -1,
        0,
        149,
        150,
        199,
        200,
        224,
        225,
        374,
        375,
        1000,
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    for _ in range(count):
        cases.append(rng.choice((
            rng.randint(-50, 450),
            rng.randint(-0x80000000, 0x7FFFFFFF),
        )))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x4CD2D0)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for age in cases:
        eax = machine.call(FUNC, regs={"eax": age & 0xFFFFFFFF}, limit=CALL_LIMIT)
        actuals.append(eax & 0xFFFFFFFF)

    for idx, (c, act) in enumerate(zip(cases, actuals, strict=True)):
        exp = model(c)
        assert act == exp, f"case {idx} mismatch: actual={act} expected={exp}"

    if args.mutation_check:
        for defect in CLAIMS:
            caught = any(
                act != model(c, defect=defect)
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
