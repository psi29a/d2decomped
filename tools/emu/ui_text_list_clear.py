#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_0049e300: Clear UI text list head DAT_007bf1a8, freeing inner node and header.

    cd tools/emu && .venv/bin/python ui_text_list_clear.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 0049e300
"""

import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_ECX, UC_X86_REG_EDX

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x0049E300
DAT_HEAD = 0x007BF1A8
INNER_FREE = 0x0049D370
MEM_FREE = 0x0040B3C0
FILE_STR = 0x006DA13C
CALL_LIMIT = 20000

CLAIMS = (
    "skip_null_check",
    "skip_inner_call",
    "pass_ptr_not_deref",
    "wrong_free_line",
    "wrong_free_file",
    "skip_clear_global",
)


def model(has_head, head_addr, inner_val, defect=None):
    inner_val &= 0xFFFFFFFF
    if not has_head and defect != "skip_null_check":
        return (0, ())
    ptr = head_addr if has_head else 0
    events = []
    if defect != "skip_inner_call":
        arg = ptr if defect == "pass_ptr_not_deref" else inner_val
        events.append(("inner", arg))
    fstr = 0 if defect == "wrong_free_file" else FILE_STR
    line = 0x68D if defect == "wrong_free_line" else 0x68E
    events.append(("free", ptr, fstr, line, 0))
    head_after = ptr if defect == "skip_clear_global" else 0
    return (head_after, tuple(events))


def fixed_cases():
    return [
        (False, 0x11111111),
        (True, 0),
        (True, 0x12345678),
        (True, 0xAABBCCDD),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    for _ in range(count):
        cases.append((rng.choice((False, True, True)), rng.getrandbits(32)))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x49E300)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    head = machine.alloc(0x20)
    events = []

    def on_inner(e):
        events.append(("inner", e.mu.reg_read(UC_X86_REG_EAX)))
        return 0

    def on_free(e):
        events.append((
            "free",
            e.mu.reg_read(UC_X86_REG_ECX),
            e.mu.reg_read(UC_X86_REG_EDX),
            e.arg(0),
            e.arg(1),
        ))
        return 0

    machine.hook(INNER_FREE, on_inner, 0)
    machine.hook(MEM_FREE, on_free, 2)

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for has_head, inner_val in cases:
        machine.w32(head, inner_val)
        machine.w32(DAT_HEAD, head if has_head else 0)
        events.clear()
        machine.call(FUNC, limit=CALL_LIMIT)
        actuals.append((machine.r32(DAT_HEAD), tuple(events)))

    for idx, (c, act) in enumerate(zip(cases, actuals, strict=True)):
        exp = model(c[0], head, c[1])
        assert act == exp, f"case {idx} mismatch: actual={act} expected={exp}"

    if args.mutation_check:
        for defect in CLAIMS:
            caught = any(
                act != model(c[0], head, c[1], defect=defect)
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
