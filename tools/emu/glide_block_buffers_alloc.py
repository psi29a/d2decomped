#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_0050f870: Glide block buffer allocation and texture-record pointer setup.

    cd tools/emu && .venv/bin/python glide_block_buffers_alloc.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 0050f870
"""

import argparse
import hashlib
import random
import sys
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

import emu

if not __debug__:
    sys.exit("glide_block_buffers_alloc.py requires assertions; do not use python -O")

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x0050F870
FOG_ALLOC = 0x0040B380
SRC_FILE = 0x006DD5E8
BUF1_ADDR = 0x00880BFC
BUF2_ADDR = 0x00880C00
TEX1_ADDR = 0x0072F6B8
TEX2_ADDR = 0x0072F6CC
CALL_LIMIT = 20000

CLAIMS = (
    "wrong_first_size",
    "wrong_second_size",
    "wrong_line_numbers",
    "swap_globals",
    "skip_tex_record_1",
    "skip_tex_record_2",
)


def model(ptr1, ptr2, init_tex1, init_tex2, defect=None):
    sz1 = 0x800 if defect == "wrong_first_size" else 0x400
    sz2 = 0x4000 if defect == "wrong_second_size" else 0x8000
    l1, l2 = (0x34, 0x33) if defect == "wrong_line_numbers" else (0x33, 0x34)
    calls = (
        (sz1, SRC_FILE, l1, 0),
        (sz2, SRC_FILE, l2, 0),
    )
    g1, g2 = (ptr2, ptr1) if defect == "swap_globals" else (ptr1, ptr2)
    t1 = init_tex1 if defect == "skip_tex_record_1" else g1
    t2 = init_tex2 if defect == "skip_tex_record_2" else g2
    return (calls, g1, g2, t1, t2)


def fixed_cases():
    return [
        (0x11110000, 0x22220000, 0xAAAA0001, 0xBBBB0002),
        (0x00000001, 0xFFFFFFFF, 0x00000000, 0x00000000),
        (0x12345678, 0x9ABCDEF0, 0xDEADBEEF, 0xCAFEBABE),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    for _ in range(count):
        cases.append((
            rng.getrandbits(32),
            rng.getrandbits(32),
            rng.getrandbits(32),
            rng.getrandbits(32),
        ))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x50F870)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    state = {"rets": [], "calls": []}

    def h_alloc(e):
        ecx = e.mu.reg_read(UC_X86_REG_ECX)
        edx = e.mu.reg_read(UC_X86_REG_EDX)
        state["calls"].append((ecx, edx, e.arg(0), e.arg(1)))
        return state["rets"].pop(0)

    machine.hook(FOG_ALLOC, h_alloc, 2)

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for ptr1, ptr2, init_tex1, init_tex2 in cases:
        state["rets"] = [ptr1, ptr2]
        state["calls"] = []
        machine.w32(BUF1_ADDR, 0)
        machine.w32(BUF2_ADDR, 0)
        machine.w32(TEX1_ADDR, init_tex1)
        machine.w32(TEX2_ADDR, init_tex2)
        machine.call(FUNC, limit=CALL_LIMIT)
        actuals.append((
            tuple(state["calls"]),
            machine.r32(BUF1_ADDR),
            machine.r32(BUF2_ADDR),
            machine.r32(TEX1_ADDR),
            machine.r32(TEX2_ADDR),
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
