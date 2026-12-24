#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_006b9eb0: Copy 64x256 16-bit texture pixels setting alpha bit 15.

    cd tools/emu && .venv/bin/python d3d_tex_copy_64x256_opaque.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 006b9eb0
"""

import argparse
import hashlib
import random
import struct
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x006B9EB0
ROWS = 64
COLS = 256
SRC_STRIDE = 0x400
CALL_LIMIT = 1_000_000

CLAIMS = (
    "omit_or_8000",
    "wrong_mask_4000",
    "only_63_rows",
    "only_255_cols",
    "wrong_src_stride_200",
    "ignore_dst_pitch",
)


def fixed_cases():
    # (dst_pitch, sample_coords, seed_val)
    return [
        (0x200, [(0, 0), (0, 255), (1, 0), (63, 255)], 1),
        (0x204, [(0, 0), (1, 0), (31, 128), (63, 255)], 2),
        (0x300, [(0, 1), (2, 200), (63, 0), (63, 255)], 3),
        (0x400, [(0, 0), (10, 10), (63, 254), (63, 255)], 4),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = []
    for i in range(count):
        pitch = rng.choice((0x200, 0x208, 0x280, 0x400))
        coords = [(rng.randint(0, 63), rng.randint(0, 255)) for _ in range(4)]
        cases.append((pitch, coords, 100 + i))
    return cases


def src_pixel(row, col, seed_val):
    return ((row * 257 + col * 13 + seed_val * 97) & 0x7FFF)


def model(dst_pitch, coords, seed_val, defect=None):
    out = []
    for row, col in coords:
        if defect == "only_63_rows" and row == 63:
            out.append(0x5555)
            continue
        if defect == "only_255_cols" and col == 255:
            out.append(0x5555)
            continue
        if defect == "wrong_src_stride_200":
            # Reading from offset row*0x200+col*2 lands in padding (0x2222) on odd rows
            px = 0x2222 if (row & 1) else src_pixel(row >> 1, col, seed_val)
        else:
            px = src_pixel(row, col, seed_val)
        if defect == "omit_or_8000":
            val = px
        elif defect == "wrong_mask_4000":
            val = px | 0x4000
        else:
            val = px | 0x8000
        if defect == "ignore_dst_pitch" and dst_pitch != 0x200 and row > 0:
            val = 0x5555
        out.append(val & 0xFFFF)
    return tuple(out)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=12)
    ap.add_argument("--seed", type=int, default=0x6B9EB0)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    src_buf = machine.alloc(ROWS * SRC_STRIDE, zero=False)
    dst_buf = machine.alloc(ROWS * 0x400, zero=False)

    cases = fixed_cases() + gen_cases(args.count, args.seed)
    actuals = []
    for dst_pitch, coords, seed_val in cases:
        # Build 64 rows of 0x400 bytes: 256 pixels + 0x200 bytes of 0x22 padding
        rows_bytes = bytearray()
        pad = b"\x22" * (SRC_STRIDE - COLS * 2)
        for r in range(ROWS):
            row_px = struct.pack(f"<{COLS}H", *(src_pixel(r, c, seed_val) for c in range(COLS)))
            rows_bytes.extend(row_px)
            rows_bytes.extend(pad)
        machine.mu.mem_write(src_buf, bytes(rows_bytes))
        machine.mu.mem_write(dst_buf, b"\x55" * (ROWS * dst_pitch))
        machine.call(FUNC, dst_pitch, ecx=src_buf, regs={"eax": dst_buf}, limit=CALL_LIMIT)
        got = tuple(machine.r16(dst_buf + r * dst_pitch + c * 2) for r, c in coords)
        actuals.append(got)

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
