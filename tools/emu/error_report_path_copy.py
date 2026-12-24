#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_00401740: Bounded copy of error-report path into 0x98a280 (clears on len >= 1024).

    cd tools/emu && .venv/bin/python error_report_path_copy.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 00401740
"""

import argparse
import hashlib
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x00401740
DST_BUF = 0x0098A280
CALL_LIMIT = 40000

CLAIMS = (
    "limit_1023",
    "limit_1025",
    "no_clear_on_overflow",
    "truncate_at_512",
    "skip_null_term_1023",
    "skip_copy_body",
)


def model(src_bytes, defect=None):
    n = len(src_bytes)
    if defect == "skip_copy_body":
        return b""
    if defect == "truncate_at_512" and n > 512:
        return src_bytes[:512]
    limit = 0x400
    if defect == "limit_1023":
        limit = 0x3FF
    elif defect == "limit_1025":
        limit = 0x401
    if n >= limit and defect != "no_clear_on_overflow":
        return b""
    copied = src_bytes[:0x3FF]
    if defect == "skip_null_term_1023" and n == 0x3FF:
        return copied + b"Z"
    return copied


def fixed_cases():
    return [
        b"",
        b"C:\\Diablo II\\Game.exe",
        b"A" * 512,
        b"B" * 1022,
        b"C" * 1023,
        b"D" * 1024,
        b"E" * 1025,
        b"F" * 1200,
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    for _ in range(count):
        n = rng.choice((0, 1, 15, 200, 600, 1022, 1023, 1024, 1025, 1100))
        s = bytes(rng.randint(65, 90) for _ in range(n))
        cases.append(s)
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x401740)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    src_buf = machine.alloc(0x800)

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for src in cases:
        machine.mu.mem_write(DST_BUF, b"Z" * 0x410)
        machine.mu.mem_write(src_buf, src + b"\x00")
        machine.call(FUNC, ecx=src_buf, limit=CALL_LIMIT)
        raw = machine.read(DST_BUF, 0x408)
        nul = raw.find(0)
        actuals.append(raw[:nul] if nul != -1 else raw)

    for idx, (c, act) in enumerate(zip(cases, actuals, strict=True)):
        exp = model(c)
        assert act == exp, f"case {idx} mismatch: len actual={len(act)} expected={len(exp)}"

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
