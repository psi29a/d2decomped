#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_006bbf60: Decode 4 bytes as a +1-biased base-255 32-bit integer.

    cd tools/emu && .venv/bin/python base255_bytes_decode.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 006bbf60
"""

import argparse
import hashlib
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x006BBF60
BIAS = 0x00FE0200
CALL_LIMIT = 5000

CLAIMS = (
    "base256_not_255",
    "skip_bias_sub",
    "wrong_bias_const",
    "reverse_byte_order",
    "sign_extend_bytes",
    "drop_b0",
)


def s8(v):
    return v - 256 if v >= 128 else v


def model(b0, b1, b2, b3, defect=None):
    if defect == "sign_extend_bytes":
        b0, b1, b2, b3 = s8(b0), s8(b1), s8(b2), s8(b3)
    if defect == "reverse_byte_order":
        b0, b1, b2, b3 = b3, b2, b1, b0
    base = 256 if defect == "base256_not_255" else 255
    bias = 0 if defect == "skip_bias_sub" else (BIAS + 1 if defect == "wrong_bias_const" else BIAS)
    low = 0 if defect == "drop_b0" else b0
    acc = (((b3 * base + b2) * base + b1) * base + low - bias) & 0xFFFFFFFF
    return acc


def fixed_cases():
    return [
        (1, 1, 1, 1),
        (2, 1, 1, 1),
        (1, 2, 3, 4),
        (0x80, 0x01, 0x01, 0x01),
        (0xFF, 0xFF, 0xFF, 0xFF),
        (0, 0, 0, 0),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    out = list(fixed_cases())
    for _ in range(count):
        out.append(tuple(rng.randint(0, 255) for _ in range(4)))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x6BBF60)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    buf = machine.alloc(0x10)
    cases = gen_cases(args.count, args.seed)
    actuals = []
    for b0, b1, b2, b3 in cases:
        machine.mu.mem_write(buf, bytes((b0, b1, b2, b3)))
        eax = machine.call(FUNC, buf, limit=CALL_LIMIT)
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
