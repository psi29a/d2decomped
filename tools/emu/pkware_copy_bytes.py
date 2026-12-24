#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_006b0830: PKWARE byte copy (dwords then 0..3 trailing bytes).

    cd tools/emu && .venv/bin/python pkware_copy_bytes.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 006b0830
"""

import argparse
import hashlib
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x006B0830
BUF_CAP = 64
CALL_LIMIT = 5000

CLAIMS = (
    "drop_tail_bytes",
    "drop_dword_loop",
    "off_by_one_short",
    "off_by_one_over",
    "zero_fill_instead",
    "skip_copy",
)


def model(src_bytes, dst_init, count, defect=None):
    out = bytearray(dst_init)
    if defect == "skip_copy":
        return bytes(out)
    if defect == "drop_tail_bytes":
        n = count & ~3
    elif defect == "drop_dword_loop":
        n = count & 3
    elif defect == "off_by_one_short":
        n = max(0, count - 1)
    elif defect == "off_by_one_over":
        n = min(len(out), count + 1)
    else:
        n = count
    if defect == "zero_fill_instead":
        out[:n] = bytes(n)
    else:
        out[:n] = src_bytes[:n]
    return bytes(out)


def fixed_cases():
    src = bytes((i * 37 + 11) & 0xFF for i in range(BUF_CAP))
    dst = bytes([0xAA] * BUF_CAP)
    return [
        (src, dst, 0),
        (src, dst, 1),
        (src, dst, 3),
        (src, dst, 4),
        (src, dst, 7),
        (src, dst, 19),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    out = list(fixed_cases())
    for _ in range(count):
        src = bytes(rng.randint(0, 255) for _ in range(BUF_CAP))
        dst = bytes(rng.randint(0, 255) for _ in range(BUF_CAP))
        n = rng.randint(0, BUF_CAP - 4)
        out.append((src, dst, n))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x6B0830)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    dst = machine.alloc(BUF_CAP)
    src = machine.alloc(BUF_CAP)

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for src_bytes, dst_init, n in cases:
        machine.mu.mem_write(src, src_bytes)
        machine.mu.mem_write(dst, dst_init)
        machine.call(FUNC, dst, src, n, cdecl=True, limit=CALL_LIMIT)
        actuals.append(bytes(machine.mu.mem_read(dst, BUF_CAP)))

    for idx, (c, act) in enumerate(zip(cases, actuals, strict=True)):
        exp = model(*c)
        assert act == exp, f"case {idx} mismatch"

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
