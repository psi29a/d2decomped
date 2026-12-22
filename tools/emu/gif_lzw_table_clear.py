#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_006c6330: Clear GIF LZW code table, reset next free code, emit clear code, reset bit width.

    cd tools/emu && .venv/bin/python gif_lzw_table_clear.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 006c6330
"""

import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_ECX, UC_X86_REG_EDX

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x006C6330
ZERO_MEM = 0x0041D300
SEND_CODE = 0x006C5A90
TABLE_SIZE = 0x4E2C
CALL_LIMIT = 20000

CLAIMS = (
    "wrong_zero_size",
    "wrong_next_free_offset",
    "skip_send_clear_code",
    "swap_send_ecx_edx",
    "skip_write_cur_bits",
    "wrong_max_code_no_minus_one",
)


def model(
    state_addr,
    output_ptr,
    init_cur_bits,
    init_bits,
    clear_code,
    table_ptr,
    defect=None,
):
    zsize = 0x4E28 if defect == "wrong_zero_size" else TABLE_SIZE
    events = [("zero", table_ptr, zsize)]
    next_free = (clear_code + (1 if defect == "wrong_next_free_offset" else 2)) & 0xFFFFFFFF
    if defect != "skip_send_clear_code":
        if defect == "swap_send_ecx_edx":
            events.append(("send", clear_code, state_addr, output_ptr))
        else:
            events.append(("send", clear_code, output_ptr, state_addr))
    cur_bits = init_cur_bits if defect == "skip_write_cur_bits" else init_bits
    shifted = (1 << (init_bits & 0x1F)) & 0xFFFFFFFF
    max_code = shifted if defect == "wrong_max_code_no_minus_one" else ((shifted - 1) & 0xFFFFFFFF)
    return (cur_bits, max_code, next_free, tuple(events))


def fixed_cases():
    return [
        (0x1000, 99, 9, 0x100, 0x50000),
        (0x2000, 12, 3, 4, 0x60000),
        (0x3000, 7, 8, 0x80, 0x70000),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    for _ in range(count):
        init_bits = rng.randint(2, 12)
        cases.append((
            rng.randint(0x1000, 0x7FFFFFFF),
            rng.randint(0, 15),
            init_bits,
            1 << (init_bits - 1),
            rng.randint(0x10000, 0x7FFFFFFF),
        ))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x6C6330)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    state_buf = machine.alloc(0x40)
    events = []

    def on_zero(e):
        events.append(("zero", e.arg(0), e.arg(1)))
        return 0

    def on_send(e):
        events.append((
            "send",
            e.mu.reg_read(UC_X86_REG_EAX),
            e.mu.reg_read(UC_X86_REG_ECX),
            e.mu.reg_read(UC_X86_REG_EDX),
        ))
        return 0

    machine.hook(ZERO_MEM, on_zero, 2)
    machine.hook(SEND_CODE, on_send, 0)

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for out_ptr, init_cur_bits, init_bits, clear_code, table_ptr in cases:
        machine.w32(state_buf + 0x00, init_cur_bits)
        machine.w32(state_buf + 0x04, 0xDEADBEEF)
        machine.w32(state_buf + 0x08, init_bits)
        machine.w32(state_buf + 0x1C, clear_code)
        machine.w32(state_buf + 0x24, 0xCAFEBABE)
        machine.w32(state_buf + 0x28, table_ptr)
        events.clear()
        machine.call(FUNC, out_ptr, regs={"esi": state_buf}, limit=CALL_LIMIT)
        actuals.append((
            machine.r32(state_buf + 0x00),
            machine.r32(state_buf + 0x04),
            machine.r32(state_buf + 0x24),
            tuple(events),
        ))

    for idx, (c, act) in enumerate(zip(cases, actuals, strict=True)):
        exp = model(state_buf, *c)
        assert act == exp, f"case {idx} mismatch: actual={act} expected={exp}"

    if args.mutation_check:
        for defect in CLAIMS:
            caught = any(
                act != model(state_buf, *c, defect=defect)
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
