#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_0045d8c0: Add signed-above-0x80 byte deltas (AL, CL) to (EDX, base_y) and store u16 pair.

    cd tools/emu && .venv/bin/python scmd_delta_pair_apply.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 0045d8c0
"""

import argparse
import hashlib
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x0045D8C0
CALL_LIMIT = 20000

CLAIMS = (
    "sign_extend_at_0x80_x",
    "sign_extend_at_0x80_y",
    "skip_sign_convert_x",
    "skip_sign_convert_y",
    "swap_out_ptrs",
    "sub_instead_of_add",
)


def decode_delta(b, at_80, skip_conv):
    v = b & 0xFF
    if skip_conv:
        return v
    if at_80:
        return v - 0x100 if v >= 0x80 else v
    return v - 0x100 if v > 0x80 else v


def model(al, cl, base_x, base_y, defect=None):
    dx = decode_delta(al, defect == "sign_extend_at_0x80_x", defect == "skip_sign_convert_x")
    dy = decode_delta(cl, defect == "sign_extend_at_0x80_y", defect == "skip_sign_convert_y")
    if defect == "sub_instead_of_add":
        ox = (base_x - dx) & 0xFFFF
        oy = (base_y - dy) & 0xFFFF
    else:
        ox = (base_x + dx) & 0xFFFF
        oy = (base_y + dy) & 0xFFFF
    if defect == "swap_out_ptrs":
        return (oy, ox)
    return (ox, oy)


def fixed_cases():
    return [
        (0x80, 0x01, 100, 200),
        (0x01, 0x80, 100, 200),
        (0x81, 0xFF, 500, 600),
        (0x00, 0x00, 0x1234, 0x5678),
        (0x7F, 0x80, 0xFFF0, 0x0010),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    for _ in range(count):
        cases.append((
            rng.choice((0, 1, 0x7F, 0x80, 0x81, 0xFF, rng.randint(0, 255))),
            rng.choice((0, 1, 0x7F, 0x80, 0x81, 0xFF, rng.randint(0, 255))),
            rng.randint(0, 0xFFFF),
            rng.randint(0, 0xFFFF),
        ))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x45D8C0)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    out_x = machine.alloc(4)
    out_y = machine.alloc(4)

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for al, cl, bx, by in cases:
        machine.w32(out_x, 0xAAAAAAAA)
        machine.w32(out_y, 0xBBBBBBBB)
        machine.call(
            FUNC,
            by,
            out_x,
            out_y,
            ecx=0x12340000 | (cl & 0xFF),
            edx=bx,
            regs={"eax": 0x56780000 | (al & 0xFF)},
            limit=CALL_LIMIT,
        )
        actuals.append((machine.r16(out_x), machine.r16(out_y)))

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
