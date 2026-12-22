#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_0050dfe0: Align Glide video area textures and copy descriptor globals.

    cd tools/emu && .venv/bin/python glide_video_area_layout.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 0050dfe0
"""

import argparse
import hashlib
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x0050DFE0
G_SRC0 = 0x00880B70
G_SRC1 = 0x00880B74
G_ADDR0 = 0x00880BE8
G_ADDR1 = 0x00880BEC
G_DST0 = 0x0072F690
G_DST1 = 0x0072F6A4
CALL_LIMIT = 20000

CLAIMS = (
    "no_align_esi",
    "no_align_ecx",
    "wrong_return_no_double",
    "wrong_bec_no_add",
    "swap_72f690_72f6a4",
    "wrong_base_const",
)


def model(ecx, edx, src0, src1, defect=None):
    mask = (edx - 1) & 0xFFFFFFFF
    esi = 0x4000 if defect == "wrong_base_const" else 0x8000
    if (esi & mask) != 0 and defect != "no_align_esi":
        esi = ((esi | mask) + 1) & 0xFFFFFFFF
    c = ecx & 0xFFFFFFFF
    if (c & mask) != 0 and defect != "no_align_ecx":
        c = ((c | mask) + 1) & 0xFFFFFFFF
    addr0 = c
    addr1 = esi if defect == "wrong_bec_no_add" else ((esi + c) & 0xFFFFFFFF)
    dst0, dst1 = (src1, src0) if defect == "swap_72f690_72f6a4" else (src0, src1)
    ret = esi if defect == "wrong_return_no_double" else ((esi * 2) & 0xFFFFFFFF)
    return ret, addr0, addr1, dst0, dst1


def fixed_cases():
    return [
        (0x10000, 0x100, 0x1111, 0x2222),
        (0x10001, 0x100, 0x1111, 0x2222),
        (0x10000, 0x10000, 0x3333, 0x4444),
        (0x12345, 0x20000, 0x5555, 0x6666),
        (0x0, 0x10, 0xAAAA, 0xBBBB),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    for _ in range(count):
        ecx = rng.randint(0, 0x00FFFFFF)
        edx = 1 << rng.randint(0, 18)
        src0 = rng.randint(0, 0xFFFFFFFF)
        src1 = rng.randint(0, 0xFFFFFFFF)
        cases.append((ecx, edx, src0, src1))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x50DFE0)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    cases = gen_cases(args.count, args.seed)
    actuals = []
    for ecx, edx, src0, src1 in cases:
        machine.w32(G_SRC0, src0)
        machine.w32(G_SRC1, src1)
        ret = machine.call(FUNC, ecx=ecx, edx=edx, limit=CALL_LIMIT)
        actuals.append((
            ret,
            machine.r32(G_ADDR0),
            machine.r32(G_ADDR1),
            machine.r32(G_DST0),
            machine.r32(G_DST1),
        ))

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
