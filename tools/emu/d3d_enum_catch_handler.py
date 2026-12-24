#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_006b4c42: Direct3D enumeration catch handler logging failure, clearing state dword, returning 0x6b43ef.

    cd tools/emu && .venv/bin/python d3d_enum_catch_handler.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 006b4c42
"""

import argparse
import hashlib
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x006B4C42
LOG_PRINTF = 0x00410610
LOG_STR = 0x006FB8D4
DAT_MODE = 0x00970E88
DAT_SLOT0 = 0x0096F83C
DAT_SLOT1 = 0x0096F95C
RESUME_ADDR = 0x006B43EF
CALL_LIMIT = 20000

CLAIMS = (
    "wrong_log_str",
    "skip_log_call",
    "clear_slot0_always",
    "clear_slot1_always",
    "swap_case_0_and_1",
    "wrong_resume_addr",
)


def model(mode, init0, init1, defect=None):
    if defect == "skip_log_call":
        log_arg = None
    elif defect == "wrong_log_str":
        log_arg = LOG_STR + 1
    else:
        log_arg = LOG_STR

    out0 = init0 & 0xFFFFFFFF
    out1 = init1 & 0xFFFFFFFF
    if defect == "clear_slot0_always":
        out0 = 0
        if mode == 1:
            out1 = 0
    elif defect == "clear_slot1_always":
        out1 = 0
        if mode == 0:
            out0 = 0
    elif defect == "swap_case_0_and_1":
        if mode == 1:
            out0 = 0
        elif mode == 0:
            out1 = 0
    else:
        if mode == 0:
            out0 = 0
        elif mode == 1:
            out1 = 0

    ret = RESUME_ADDR + 1 if defect == "wrong_resume_addr" else RESUME_ADDR
    return (ret, log_arg, out0, out1)


def fixed_cases():
    return [
        (0, 0x11111111, 0x22222222),
        (1, 0x33333333, 0x44444444),
        (2, 0x55555555, 0x66666666),
        (0xFFFFFFFF, 0xAAAAAAAA, 0xBBBBBBBB),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    for _ in range(count):
        mode = rng.choice((0, 1, 2, 3, 0xFFFFFFFF, rng.getrandbits(32)))
        cases.append((mode, rng.getrandbits(32), rng.getrandbits(32)))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x6B4C42)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    state = {"log": None}

    def h_log(e):
        state["log"] = e.arg(0)
        return 0

    machine.hook(LOG_PRINTF, h_log, 0)

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for mode, init0, init1 in cases:
        machine.w32(DAT_MODE, mode)
        machine.w32(DAT_SLOT0, init0)
        machine.w32(DAT_SLOT1, init1)
        state["log"] = None
        eax = machine.call(FUNC, limit=CALL_LIMIT)
        actuals.append((eax & 0xFFFFFFFF, state["log"], machine.r32(DAT_SLOT0), machine.r32(DAT_SLOT1)))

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
