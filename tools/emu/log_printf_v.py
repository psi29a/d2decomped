#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_004106b0: Variadic log printf wrapper forwarding to FUN_00410340.

    cd tools/emu && .venv/bin/python log_printf_v.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 004106b0
"""

import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x004106B0
STR_EMPTY = 0x006CC837
FN_ASSERT_FMT = 0x00408090
FN_ASSERT_LOG = 0x00408A60
FN_EXIT = 0x00681E09
FN_LOG_CORE = 0x00410340
CALL_LIMIT = 20000

CLAIMS = (
    "wrong_assert_line",
    "skip_null_tag_default",
    "wrong_edx_flag",
    "wrong_first_stack_arg",
    "swap_fmt_and_va",
    "skip_log_call",
)


class AssertAbort(Exception):
    pass


def fixed_cases():
    return [
        (0, 0, 0x1111, 0x2222),
        (0x12340000, 0, 0x3333, 0x4444),
        (0, 0x20000000, 0x5555, 0x6666),
        (0x12340000, 0x20000000, 0x7777, 0x8888),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    return [
        (
            rng.choice((0, rng.getrandbits(32) | 0x1000)),
            rng.choice((0, rng.getrandbits(32) | 0x1000, rng.getrandbits(32) | 0x1000)),
            rng.getrandbits(32),
            rng.getrandbits(32),
        )
        for _ in range(count)
    ]


def model(tag, fmt, va0, va1, defect=None):
    if fmt == 0:
        line = 0x150 if defect == "wrong_assert_line" else 0x14F
        return ("assert", line)
    if defect == "skip_log_call":
        return ("ok", None)
    eff_tag = tag if (defect == "skip_null_tag_default" or tag != 0) else STR_EMPTY
    edx = 0 if defect == "wrong_edx_flag" else 1
    a0 = 1 if defect == "wrong_first_stack_arg" else 0
    if defect == "swap_fmt_and_va":
        return ("ok", (eff_tag, edx, a0, va0, fmt, va1))
    return ("ok", (eff_tag, edx, a0, fmt, va0, va1))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x4106B0)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    state = {"line": None, "call": None}

    def on_assert_fmt(e):
        state["line"] = e.arg(0)
        return STR_EMPTY

    def on_assert_log(e):
        return 0

    def on_exit(e):
        raise AssertAbort()

    def on_log_core(e):
        ecx = e.mu.reg_read(UC_X86_REG_ECX)
        edx = e.mu.reg_read(UC_X86_REG_EDX)
        a0 = e.arg(0)
        a1 = e.arg(1)
        va = e.arg(2)
        state["call"] = (ecx, edx, a0, a1, e.r32(va), e.r32(va + 4))
        return 0

    machine.hook(FN_ASSERT_FMT, on_assert_fmt, 0)
    machine.hook(FN_ASSERT_LOG, on_assert_log, 0)
    machine.hook(FN_EXIT, on_exit, 0)
    machine.hook(FN_LOG_CORE, on_log_core, 3)

    cases = fixed_cases() + gen_cases(args.count, args.seed)
    actuals = []
    for tag, fmt, va0, va1 in cases:
        state["line"] = None
        state["call"] = None
        try:
            machine.call(FUNC, tag, fmt, va0, va1, cdecl=True, limit=CALL_LIMIT)
            act = ("ok", state["call"])
        except AssertAbort:
            act = ("assert", state["line"])
        actuals.append(act)
        exp = model(tag, fmt, va0, va1)
        assert act == exp, f"mismatch {(tag, fmt)}: got {act}, exp {exp}"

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
