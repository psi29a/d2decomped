#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_006c7fa0: Apply 256-entry GDI palette with R/B swap.

    cd tools/emu && .venv/bin/python gdi_palette_apply.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 006c7fa0
"""

import argparse
import hashlib
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x006C7FA0
IAT_SET_PALETTE_ENTRIES = 0x006CC0A8
STUB_SET_PALETTE = 0x00401000
DAT_BGR_PAL = 0x00989C40
DAT_HPAL = 0x0098A160
DAT_RAW_PAL = 0x007C8CC8
CALL_LIMIT = 50000

CLAIMS = (
    "no_rb_swap",
    "wrong_green_byte",
    "wrong_palette_count",
    "wrong_palette_start",
    "wrong_hpal_handle",
    "no_copy_raw_pal",
)


def model(src_bytes, hpal, src_addr, defect=None):
    bgr = bytearray(0x400)
    for i in range(256):
        r, g, b = src_bytes[i * 4], src_bytes[i * 4 + 1], src_bytes[i * 4 + 2]
        if defect == "no_rb_swap":
            bgr[i * 4], bgr[i * 4 + 1], bgr[i * 4 + 2] = r, g, b
        elif defect == "wrong_green_byte":
            bgr[i * 4], bgr[i * 4 + 1], bgr[i * 4 + 2] = b, 0, r
        else:
            bgr[i * 4], bgr[i * 4 + 1], bgr[i * 4 + 2] = b, g, r
        bgr[i * 4 + 3] = 0xAA
    h = 0 if defect == "wrong_hpal_handle" else (hpal & 0xFFFFFFFF)
    start = 1 if defect == "wrong_palette_start" else 0
    cnt = 0x80 if defect == "wrong_palette_count" else 0x100
    ev = (("set_pal", h, start, cnt, src_addr),)
    raw = bytes([0x55] * 0x400) if defect == "no_copy_raw_pal" else src_bytes
    return (bytes(bgr), raw, ev)


def fixed_cases():
    p0 = b"".join(bytes(t) for t in ((i, (i * 3) & 0xFF, (255 - i) & 0xFF, i & 7) for i in range(256)))
    p1 = bytes([0x10, 0x20, 0x30, 0x40] * 256)
    return [(p0, 0x12345678), (p1, 0xABCDEF01)]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    for _ in range(count):
        cases.append((rng.randbytes(0x400), rng.getrandbits(32)))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x6C7FA0)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    src_buf = machine.alloc(0x400)
    machine.w32(IAT_SET_PALETTE_ENTRIES, STUB_SET_PALETTE)
    state = {"events": []}

    def on_set_pal(e):
        state["events"].append(("set_pal", e.arg(0), e.arg(1), e.arg(2), e.arg(3)))
        return 0x100

    machine.hook(STUB_SET_PALETTE, on_set_pal, 4)

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for src_bytes, hpal in cases:
        state["events"].clear()
        machine.mu.mem_write(src_buf, src_bytes)
        machine.mu.mem_write(DAT_BGR_PAL, bytes([0xAA] * 0x400))
        machine.mu.mem_write(DAT_RAW_PAL, bytes([0x55] * 0x400))
        machine.w32(DAT_HPAL, hpal)
        machine.call(FUNC, ecx=src_buf, limit=CALL_LIMIT)
        actuals.append((
            machine.read(DAT_BGR_PAL, 0x400),
            machine.read(DAT_RAW_PAL, 0x400),
            tuple(state["events"]),
        ))

    for idx, (c, act) in enumerate(zip(cases, actuals, strict=True)):
        exp = model(*c, src_buf)
        assert act == exp, f"case {idx} mismatch"

    if args.mutation_check:
        for defect in CLAIMS:
            caught = any(
                act != model(*c, src_buf, defect=defect)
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
