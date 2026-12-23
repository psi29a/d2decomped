#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_0050dbe0: Pack Glide vertex ARGB colour from light table row into [ECX+8].

    cd tools/emu && .venv/bin/python glide_vertex_color_rgb.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 0050dbe0
"""

import argparse
import hashlib
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x0050DBE0
DAT_G = 0x00880B58
DAT_B = 0x00880B59
DAT_R = 0x00880B5A
DAT_TBL = 0x00880B5C
CALL_LIMIT = 20000

CLAIMS = (
    "use_full_edx",
    "zero_alpha",
    "swap_r_g",
    "swap_g_b",
    "wrong_vertex_offset",
    "wrong_row_stride",
)


def model(table, edx, ir, ig, ib, defect=None):
    row_idx = (edx & 0x1FF) if defect == "use_full_edx" else (edx & 0xFF)
    shift = 7 if defect == "wrong_row_stride" else 8
    base = row_idx << shift
    r = table[(base + ir) % len(table)]
    g = table[(base + ig) % len(table)]
    b = table[(base + ib) % len(table)]
    if defect == "swap_r_g":
        r, g = g, r
    elif defect == "swap_g_b":
        g, b = b, g
    alpha = 0x00000000 if defect == "zero_alpha" else 0xFF000000
    packed = alpha | (r << 16) | (g << 8) | b
    if defect == "wrong_vertex_offset":
        return (0xDEADBEEF, packed)
    return (packed, 0xDEADBEEF)


def fixed_cases():
    return [
        (0x00000000, 1, 2, 3),
        (0x00000105, 4, 8, 12),
        (0xFFFF01FF, 0x10, 0x20, 0x30),
        (0x00000013, 0xFF, 0x00, 0x7F),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    for _ in range(count):
        cases.append((
            rng.randint(0, 0xFFFFFFFF),
            rng.randint(0, 255),
            rng.randint(0, 255),
            rng.randint(0, 255),
        ))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x50DBE0)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    rng_tbl = random.Random(0x1337)
    table = bytes(rng_tbl.randint(0, 255) for _ in range(0x20000))
    tbl_addr = machine.alloc(len(table), zero=False)
    machine.mu.mem_write(tbl_addr, table)
    machine.w32(DAT_TBL, tbl_addr)
    vtx = machine.alloc(0x20)
    vtx_view = machine.view("glide_vertex", vtx)

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for edx, ir, ig, ib in cases:
        machine.mu.mem_write(DAT_G, bytes([ig, ib, ir]))
        vtx_view.argb = 0xDEADBEEF
        machine.w32(vtx + 12, 0xDEADBEEF)
        machine.call(FUNC, ecx=vtx, edx=edx, limit=CALL_LIMIT)
        actuals.append((vtx_view.argb, machine.r32(vtx + 12)))

    for idx, (c, act) in enumerate(zip(cases, actuals, strict=True)):
        exp = model(table, *c)
        assert act == exp, f"case {idx} mismatch: actual={act} expected={exp}"

    if args.mutation_check:
        for defect in CLAIMS:
            caught = any(act != model(table, *c, defect=defect) for c, act in zip(cases, actuals, strict=True))
            assert caught, f"mutation not caught: {defect}"

    print(
        f"OK: {len(cases)} cases, {len(CLAIMS)} mutations"
        if args.mutation_check
        else f"OK: {len(cases)} cases"
    )


if __name__ == "__main__":
    main()
