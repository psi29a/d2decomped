#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_004fcd40: Widen narrow text into zeroed 0x800-byte stack buffer, call FUN_004fb790.

    cd tools/emu && .venv/bin/python frontend_textbox_set_narrow.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 004fcd40
"""

import argparse
import hashlib
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x004FCD40
NARROW_TO_WIDE = 0x00526F20
SET_WIDE = 0x004FB790
CALL_LIMIT = 20000

CLAIMS = (
    "skip_zero_buf",
    "wrong_widen_limit",
    "skip_widen_call",
    "wrong_box_ecx",
    "swap_line_col",
    "wrong_buf_ptr",
)


def model(box, narrow_ptr, line, col, defect=None):
    events = []
    if defect != "skip_widen_call":
        zeroed = defect != "skip_zero_buf"
        lim = 0x200 if defect == "wrong_widen_limit" else 0x400
        events.append(("widen", narrow_ptr, lim, zeroed))
    b = (box ^ 1) if defect == "wrong_box_ecx" else box
    ln, cl = (col, line) if defect == "swap_line_col" else (line, col)
    same_buf = defect != "wrong_buf_ptr"
    events.append(("set_wide", b, same_buf, ln, cl))
    return tuple(events)


def fixed_cases():
    return [
        (0x1000, 0x2000, 0, 1),
        (0x1234, 0x5678, 5, 2),
        (0xABCD, 0xDEAD, 10, 0),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    for _ in range(count):
        cases.append((
            rng.randint(0x1000, 0xFFFF),
            rng.randint(0x1000, 0xFFFF),
            rng.randint(0, 100),
            rng.randint(0, 10),
        ))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x4FCD40)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    state = {"buf": None}
    events = []

    def h_widen(e):
        buf = e.mu.reg_read(UC_X86_REG_ECX)
        state["buf"] = buf
        zeroed = all(b == 0 for b in e.read(buf, 0x800))
        events.append(("widen", e.mu.reg_read(UC_X86_REG_EDX), e.arg(0), zeroed))
        return 0

    def h_set_wide(e):
        same_buf = e.mu.reg_read(UC_X86_REG_EDX) == state["buf"]
        events.append(("set_wide", e.mu.reg_read(UC_X86_REG_ECX), same_buf, e.arg(0), e.arg(1)))
        return 0

    machine.hook(NARROW_TO_WIDE, h_widen, 1)
    machine.hook(SET_WIDE, h_set_wide, 2)
    local_buf_addr = emu.STACK + emu.STACK_SIZE - 0x1000 - 0x810
    stack_poison = bytes([0xA5]) * 0x800

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for box, narrow_ptr, line, col in cases:
        state["buf"] = None
        events.clear()
        machine.mu.mem_write(local_buf_addr, stack_poison)
        machine.call(FUNC, line, col, ecx=box, edx=narrow_ptr, limit=CALL_LIMIT)
        actuals.append(tuple(events))

    for idx, (c, act) in enumerate(zip(cases, actuals, strict=True)):
        exp = model(*c)
        assert act == exp, f"case {idx} mismatch: actual={act} expected={exp}"

    if args.mutation_check:
        for defect in CLAIMS:
            caught = any(act != model(*c, defect=defect) for c, act in zip(cases, actuals, strict=True))
            assert caught, f"mutation not caught: {defect}"

    print(
        f"OK: {len(cases)} cases, {len(CLAIMS)} mutations"
        if args.mutation_check
        else f"OK: {len(cases)} cases"
    )


if __name__ == "__main__":
    main()
