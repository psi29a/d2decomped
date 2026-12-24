#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_00451400: Allocate and link a new 500-entry input record chunk onto DAT_0070f7a0.

    cd tools/emu && .venv/bin/python input_record_chunk_append.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 00451400
"""

import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x00451400
FOG_ALLOC = 0x0040B380
SRC_FILE = 0x006D5F04
TAIL_ADDR = 0x0070F7A0
CHUNK_SIZE = 0x1F4C
OFF_COUNT = 0x1F40
OFF_CURSOR = 0x1F44
OFF_NEXT = 0x1F48
CALL_LIMIT = 20000

CLAIMS = (
    "wrong_alloc_size",
    "wrong_alloc_line",
    "skip_zero_count",
    "skip_zero_cursor",
    "skip_link_prev",
    "skip_update_tail",
)


def model(prev_ptr, new_ptr, init_count, init_cursor, init_prev_next, defect=None):
    sz = 0x1F48 if defect == "wrong_alloc_size" else CHUNK_SIZE
    line = 0x36 if defect == "wrong_alloc_line" else 0x35
    alloc_call = (sz, SRC_FILE, line, 0)
    out_count = init_count if defect == "skip_zero_count" else 0
    out_cursor = init_cursor if defect == "skip_zero_cursor" else 0
    out_prev_next = init_prev_next if defect == "skip_link_prev" else new_ptr
    out_tail = prev_ptr if defect == "skip_update_tail" else new_ptr
    return (new_ptr, alloc_call, out_count, out_cursor, 0, out_prev_next, out_tail)


def fixed_cases(prev_buf, new_buf):
    return [
        (prev_buf, new_buf, 0x11111111, 0x22222222, 0x33333333),
        (prev_buf, new_buf, 0xFFFFFFFF, 0xAAAAAAAA, 0x55555555),
    ]


def gen_cases(count, seed, prev_buf, new_buf):
    rng = random.Random(seed)
    cases = list(fixed_cases(prev_buf, new_buf))
    for _ in range(count):
        cases.append((
            prev_buf,
            new_buf,
            rng.getrandbits(32),
            rng.getrandbits(32),
            rng.getrandbits(32),
        ))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x451400)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    prev_buf = machine.alloc(0x2000)
    new_buf = machine.alloc(0x2000)
    state = {"ret": new_buf, "call": None}

    def h_alloc(e):
        ecx = e.mu.reg_read(UC_X86_REG_ECX)
        edx = e.mu.reg_read(UC_X86_REG_EDX)
        state["call"] = (ecx, edx, e.arg(0), e.arg(1))
        return state["ret"]

    machine.hook(FOG_ALLOC, h_alloc, 2)

    cases = gen_cases(args.count, args.seed, prev_buf, new_buf)
    actuals = []
    for prev_ptr, new_ptr, icnt, icur, ipnext in cases:
        state["ret"] = new_ptr
        state["call"] = None
        machine.w32(TAIL_ADDR, prev_ptr)
        machine.w32(prev_ptr + OFF_NEXT, ipnext)
        machine.w32(new_ptr + OFF_COUNT, icnt)
        machine.w32(new_ptr + OFF_CURSOR, icur)
        machine.w32(new_ptr + OFF_NEXT, 0xDEADBEEF)
        eax = machine.call(FUNC, limit=CALL_LIMIT)
        actuals.append((
            eax & 0xFFFFFFFF,
            state["call"],
            machine.r32(new_ptr + OFF_COUNT),
            machine.r32(new_ptr + OFF_CURSOR),
            machine.r32(new_ptr + OFF_NEXT),
            machine.r32(prev_ptr + OFF_NEXT),
            machine.r32(TAIL_ADDR),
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
