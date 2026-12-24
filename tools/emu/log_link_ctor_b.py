#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_0040fe10: SEH-guarded two-dword link constructor B in LogManager.cpp.

    cd tools/emu && .venv/bin/python log_link_ctor_b.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 0040fe10
"""

import argparse
import hashlib
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x0040FE10
G_COOKIE = 0x00749DE0
CALL_LIMIT = 20000

CLAIMS = (
    "return_zero",
    "keep_field0",
    "keep_field4",
    "clobber_sentinel",
    "set_field0_one",
    "set_field4_minus_one",
)


def fixed_cases():
    return [
        (0x11111111, 0x22222222, 0x33333333, 0xAABBCCDD),
        (0xFFFFFFFF, 0xFFFFFFFF, 0xDEADBEEF, 0x12345678),
        (0x00000000, 0x00000000, 0xCAFEBABE, 0x00000000),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    return [
        (
            rng.getrandbits(32),
            rng.getrandbits(32),
            rng.getrandbits(32),
            rng.getrandbits(32),
        )
        for _ in range(count)
    ]


def model(self_ptr, init0, init4, sentinel, defect=None):
    ret = 0 if defect == "return_zero" else (self_ptr & 0xFFFFFFFF)
    f0 = init0 if defect == "keep_field0" else (1 if defect == "set_field0_one" else 0)
    f4 = (
        init4
        if defect == "keep_field4"
        else (0xFFFFFFFF if defect == "set_field4_minus_one" else 0)
    )
    f8 = 0 if defect == "clobber_sentinel" else (sentinel & 0xFFFFFFFF)
    return (ret, f0 & 0xFFFFFFFF, f4 & 0xFFFFFFFF, f8)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x40FE10)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    obj = machine.alloc(16)

    cases = fixed_cases() + gen_cases(args.count, args.seed)
    actuals = []
    for init0, init4, sentinel, cookie in cases:
        machine.w32(G_COOKIE, cookie)
        machine.w32(obj + 0, init0)
        machine.w32(obj + 4, init4)
        machine.w32(obj + 8, sentinel)
        eax = machine.call(FUNC, ecx=obj, limit=CALL_LIMIT)
        actuals.append(
            (eax & 0xFFFFFFFF, machine.r32(obj), machine.r32(obj + 4), machine.r32(obj + 8))
        )

    for idx, (c, act) in enumerate(zip(cases, actuals, strict=True)):
        exp = model(obj, c[0], c[1], c[2])
        assert act == exp, f"case {idx} mismatch: actual={act} expected={exp}"

    if args.mutation_check:
        for defect in CLAIMS:
            caught = any(
                act != model(obj, c[0], c[1], c[2], defect=defect)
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
