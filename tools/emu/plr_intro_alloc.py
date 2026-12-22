#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_00572560: Allocate a player-intro bitreader pair (two 8-byte zeroed buffers + two 0x14-byte readers).

    cd tools/emu && .venv/bin/python plr_intro_alloc.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 00572560
"""

import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x00572560
ALLOC_CHECKED = 0x0040B430
BITREADER_INIT = 0x00410E40
SRC_FILE = 0x006E1548
CALL_LIMIT = 20000

CLAIMS = (
    "wrong_outer_size",
    "wrong_reader_size",
    "wrong_line",
    "skip_zero_buf",
    "skip_second_init",
    "swap_slots",
)


def model(pool, alloc_ptrs, defect=None):
    p_outer, p_r0, p_b0, p_r1, p_b1 = alloc_ptrs
    outer_sz = 12 if defect == "wrong_outer_size" else 8
    reader_sz = 0x10 if defect == "wrong_reader_size" else 0x14
    line1 = 0xC9 if defect == "wrong_line" else 0xC4
    allocs = (
        (pool, outer_sz, SRC_FILE, line1, 0),
        (pool, reader_sz, SRC_FILE, 0xC5, 0),
        (pool, 8, SRC_FILE, 0xC6, 0),
        (pool, reader_sz, SRC_FILE, 0xCB, 0),
        (pool, 8, SRC_FILE, 0xCC, 0),
    )
    buf_vals = (0x55555555, 0x55555555) if defect == "skip_zero_buf" else (0, 0)
    inits = [(p_r0, p_b0, 8, buf_vals)]
    if defect != "skip_second_init":
        inits.append((p_r1, p_b1, 8, buf_vals))
    slots = (p_r1, p_r0) if defect == "swap_slots" else (p_r0, p_r1)
    return (p_outer, allocs, tuple(inits), slots)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x572560)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    ctx = machine.alloc(0x40)
    pool_buf = machine.alloc(0x2000)

    state = {"allocs": [], "inits": [], "ptrs": (), "idx": 0}

    def on_alloc(e):
        state["allocs"].append((
            e.mu.reg_read(UC_X86_REG_ECX),
            e.mu.reg_read(UC_X86_REG_EDX),
            e.arg(0),
            e.arg(1),
            e.arg(2),
        ))
        p = state["ptrs"][state["idx"]]
        state["idx"] += 1
        return p

    def on_init(e):
        rptr, bptr, sz = e.arg(0), e.arg(1), e.arg(2)
        state["inits"].append((rptr, bptr, sz, (e.r32(bptr), e.r32(bptr + 4))))
        return 0

    machine.hook(ALLOC_CHECKED, on_alloc, 3)
    machine.hook(BITREADER_INIT, on_init, 3)

    rng = random.Random(args.seed)
    cases = [
        (0, tuple(pool_buf + i * 0x40 for i in range(5))),
        (0x12345678, tuple(pool_buf + 0x200 + i * 0x40 for i in range(5))),
        (0xDEADBEEF, tuple(pool_buf + 0x400 + i * 0x40 for i in range(5))),
    ]
    for i in range(args.count):
        base = pool_buf + (i % 12) * 0x200
        cases.append((rng.getrandbits(32), tuple(base + j * 0x40 for j in range(5))))

    actuals = []
    for pool, ptrs in cases:
        machine.w32(ctx + 0x1C, pool)
        for p in ptrs:
            machine.mu.mem_write(p, b"\x55" * 0x20)
        state["allocs"].clear()
        state["inits"].clear()
        state["ptrs"] = ptrs
        state["idx"] = 0
        eax = machine.call(FUNC, ecx=ctx, limit=CALL_LIMIT)
        slots = (machine.r32(ptrs[0]), machine.r32(ptrs[0] + 4))
        actuals.append((eax & 0xFFFFFFFF, tuple(state["allocs"]), tuple(state["inits"]), slots))

    for idx, ((p, ptrs), act) in enumerate(zip(cases, actuals, strict=True)):
        exp = model(p, ptrs)
        assert act == exp, f"case {idx} mismatch: actual={act} expected={exp}"

    if args.mutation_check:
        for defect in CLAIMS:
            caught = any(
                act != model(p, ptrs, defect=defect)
                for (p, ptrs), act in zip(cases, actuals, strict=True)
            )
            assert caught, f"mutation not caught: {defect}"

    print(
        f"OK: {len(cases)} cases, {len(CLAIMS)} mutations"
        if args.mutation_check
        else f"OK: {len(cases)} cases"
    )


if __name__ == "__main__":
    main()
