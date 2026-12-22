#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_006c5b10: PCX RLE scanline encoder advancing *src_ptr and *dst_ptr.

    cd tools/emu && .venv/bin/python pcx_rle_encode_scanline.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 006c5b10
"""

import argparse
import hashlib
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x006C5B10
CALL_LIMIT = 50000

CLAIMS = (
    "max_run_62_instead_of_63",
    "rle_threshold_0xc1",
    "always_emit_count_byte",
    "never_emit_count_for_high_byte",
    "dont_advance_src_ptr",
    "dont_advance_dst_ptr",
)


def fixed_cases():
    return [
        b"\x00",
        b"\xbf\xc0\xc1\xff",
        b"A" * 63,
        b"A" * 64,
        b"A" * 130,
        b"\x01\x02\x02\x03\xc0\x04\x04\x04",
        b"\xff" * 65,
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = []
    for _ in range(count):
        parts = []
        for _ in range(rng.randint(1, 10)):
            b = rng.choice((0, 1, 0x41, 0xBF, 0xC0, 0xC1, 0xFF, rng.randint(0, 255)))
            n = rng.choice((1, 1, 2, 3, 10, 63, 64))
            parts.append(bytes([b]) * n)
        cases.append(b"".join(parts)[:180])
    return cases


def model(data, defect=None):
    max_run = 62 if defect == "max_run_62_instead_of_63" else 63
    thresh = 0xC1 if defect == "rle_threshold_0xc1" else 0xC0
    out = bytearray()
    i = 0
    n = len(data)
    while i < n:
        b = data[i]
        run = 1
        i += 1
        while i < n and data[i] == b and run < max_run:
            run += 1
            i += 1
        if defect == "always_emit_count_byte":
            emit_cnt = True
        elif defect == "never_emit_count_for_high_byte":
            emit_cnt = run > 1
        else:
            emit_cnt = run > 1 or b >= thresh
        if emit_cnt:
            out.append(0xC0 | run)
        out.append(b)
    src_adv = 0 if defect == "dont_advance_src_ptr" else n
    dst_adv = 0 if defect == "dont_advance_dst_ptr" else len(out)
    return (bytes(out), src_adv, dst_adv)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x6C5B10)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    src_buf = machine.alloc(0x200)
    dst_buf = machine.alloc(0x400)
    src_pp = machine.alloc(0x10)
    dst_pp = machine.alloc(0x10)

    cases = fixed_cases() + gen_cases(args.count, args.seed)
    actuals = []
    for data in cases:
        machine.mu.mem_write(src_buf, data)
        machine.mu.mem_write(dst_buf, bytes(0x400))
        machine.w32(src_pp, src_buf)
        machine.w32(dst_pp, dst_buf)
        machine.call(FUNC, edx=dst_pp, regs={"eax": len(data), "edi": src_pp}, limit=CALL_LIMIT)
        src_adv = machine.r32(src_pp) - src_buf
        dst_adv = machine.r32(dst_pp) - dst_buf
        actuals.append((machine.read(dst_buf, dst_adv), src_adv, dst_adv))

    for idx, (c, act) in enumerate(zip(cases, actuals, strict=True)):
        exp = model(c)
        assert act == exp, f"case {idx} mismatch: actual={act} expected={exp}"

    print(f"OK: {len(cases)} cases")
    if args.mutation_check:
        for defect in CLAIMS:
            caught = any(
                act != model(c, defect=defect)
                for c, act in zip(cases, actuals, strict=True)
            )
            assert caught, f"mutation not caught: {defect}"
        print(f"MUTATION-CHECK OK: {len(CLAIMS)}/{len(CLAIMS)} caught")


if __name__ == "__main__":
    main()
