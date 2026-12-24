#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_0044df30: Clamp growable-array chunk size to power of two or cap at 0x15.

    cd tools/emu && .venv/bin/python ts_growable_array_capacity_clamp.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 0044df30
"""

import argparse
import hashlib
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x0044DF30
CALL_LIMIT = 20000

CLAIMS = (
    "cap_at_0x14",
    "skip_store_on_cap",
    "store_below_cap",
    "return_zero_for_zero",
    "single_clear_bit_only",
    "signed_cap_compare",
)


def model(req, init_field, defect=None):
    u = req & 0xFFFFFFFF
    if defect == "signed_cap_compare":
        s = u - 0x100000000 if u >= 0x80000000 else u
        is_cap = s >= 0x15
    elif defect == "cap_at_0x14":
        is_cap = u >= 0x14
    else:
        is_cap = u >= 0x15

    if is_cap:
        field = init_field if defect == "skip_store_on_cap" else 0x15
        return (0x15, field)

    x = u
    if defect == "single_clear_bit_only":
        c = (x - 1) & x
        if c != 0:
            x = c
    else:
        while True:
            c = (x - 1) & x
            if c == 0:
                break
            x = c

    if x < 1 and defect != "return_zero_for_zero":
        x = 1
    field = x if defect == "store_below_cap" else init_field
    return (x, field)


def fixed_cases():
    return [
        (0, 0x99),
        (1, 0x99),
        (2, 0x99),
        (3, 0x99),
        (7, 0x99),
        (0x14, 0x99),
        (0x15, 0x99),
        (0x80000000, 0x99),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    for _ in range(count):
        req = rng.choice((
            rng.randrange(0x20),
            rng.getrandbits(32),
            0xFFFFFFFF,
        ))
        cases.append((req, rng.getrandbits(32)))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x44DF30)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    obj = machine.alloc(0x20)

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for req, init_field in cases:
        machine.w32(obj + 0x0C, init_field)
        eax = machine.call(FUNC, req, ecx=obj, limit=CALL_LIMIT)
        actuals.append((eax & 0xFFFFFFFF, machine.r32(obj + 0x0C)))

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
