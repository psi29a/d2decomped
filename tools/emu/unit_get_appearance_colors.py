#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_00463130: Fetch current unit's 16-byte appearance color array.

    cd tools/emu && .venv/bin/python unit_get_appearance_colors.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 00463130
"""

import argparse
import hashlib
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x00463130
FN_GET_UNIT = 0x00463DD0
FN_FILL_APP = 0x0063E510
CALL_LIMIT = 20000

CLAIMS = (
    "off_by_one_min_len",
    "ignore_null_unit",
    "zero_init_out_buf",
    "swap_scratch_and_out_args",
    "return_zero_on_success",
    "skip_init_last_dword",
)


def fixed_cases():
    return [
        (0x10, 0x10002000),
        (0x0F, 0x10002000),
        (0x10, 0),
        (0x00, 0),
        (0x20, 0x20003000),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    return [
        (
            rng.choice((0, 1, 15, 16, 17, 32, 0x100)),
            rng.choice((0, rng.getrandbits(32) | 0x1000)),
        )
        for _ in range(count)
    ]


def model(buf_len, unit, defect=None):
    too_small = (buf_len <= 0x10) if defect == "off_by_one_min_len" else (buf_len < 0x10)
    null_unit = False if defect == "ignore_null_unit" else (unit == 0)
    if too_small or null_unit:
        return (0, (0x11111111,) * 4, None)
    if defect == "zero_init_out_buf":
        init = (0, 0, 0, 0)
    elif defect == "skip_init_last_dword":
        init = (0xFFFFFFFF, 0xFFFFFFFF, 0xFFFFFFFF, 0x11111111)
    else:
        init = (0xFFFFFFFF,) * 4
    out_is_third = (defect != "swap_scratch_and_out_args")
    ret = 0 if defect == "return_zero_on_success" else 1
    return (ret, init, (unit, out_is_third))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x463130)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    out_buf = machine.alloc(0x20)
    state = {"unit": 0, "fill_call": None}

    def on_get_unit(e):
        return state["unit"]

    def on_fill_app(e):
        u = e.arg(0)
        arg1 = e.arg(1)
        arg2 = e.arg(2)
        state["fill_call"] = (u, arg2 == out_buf and arg1 != out_buf)
        return 0

    machine.hook(FN_GET_UNIT, on_get_unit, 0)
    machine.hook(FN_FILL_APP, on_fill_app, 3)

    cases = fixed_cases() + gen_cases(args.count, args.seed)
    actuals = []
    for buf_len, unit in cases:
        state["unit"] = unit
        state["fill_call"] = None
        for i in range(4):
            machine.w32(out_buf + i * 4, 0x11111111)
        ret = machine.call(FUNC, ecx=out_buf, edx=buf_len, limit=CALL_LIMIT) & 0xFFFFFFFF
        dwords = tuple(machine.r32(out_buf + i * 4) for i in range(4))
        act = (ret, dwords, state["fill_call"])
        actuals.append(act)
        exp = model(buf_len, unit)
        assert act == exp, f"mismatch {(buf_len, unit)}: got {act}, exp {exp}"

    if args.mutation_check:
        for claim in CLAIMS:
            caught = any(
                model(*c, defect=claim) != act
                for c, act in zip(cases, actuals)
            )
            assert caught, f"mutation not caught: {claim}"
        print(f"OK {len(cases)} cases, {len(CLAIMS)}/{len(CLAIMS)} mutations caught")
    else:
        print(f"OK {len(cases)} cases")


if __name__ == "__main__":
    main()
