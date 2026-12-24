#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_0040b3f0: Checked wrapper around pool_grow_block (pool=0) reporting error class 2 on null.

    cd tools/emu && .venv/bin/python pool_grow_global_checked.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 0040b3f0
"""

import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x0040B3F0
POOL_GROW = 0x0040A1F0
ERROR_REPORT = 0x00408900
ERR_TAG = 0x006CC837
CALL_LIMIT = 20000

CLAIMS = (
    "pass_nonzero_pool_ecx",
    "swap_file_line_to_grow",
    "skip_null_error_report",
    "report_on_nonnull_result",
    "wrong_error_class",
    "wrong_error_tag_ptr",
)


def model(ptr, size, file_ptr, line, unused, grow_ret, defect=None):
    _ = unused
    pool_ecx = ptr if defect == "pass_nonzero_pool_ecx" else 0
    f_arg, l_arg = (line, file_ptr) if defect == "swap_file_line_to_grow" else (file_ptr, line)
    events = [("grow", pool_ecx, ptr, size, f_arg, l_arg)]
    should_err = (grow_ret != 0) if defect == "report_on_nonnull_result" else (grow_ret == 0)
    if should_err and defect != "skip_null_error_report":
        err_cls = 1 if defect == "wrong_error_class" else 2
        tag = 0 if defect == "wrong_error_tag_ptr" else ERR_TAG
        events.append(("error", err_cls, file_ptr, line, tag))
    return (grow_ret, tuple(events))


def fixed_cases():
    return [
        (0x1000, 0x40, 0x2000, 123, 0x999, 0x3000),
        (0x1000, 0x40, 0x2000, 456, 0x888, 0),
        (0, 0x80, 0x2100, 789, 0, 0x4000),
        (0, 0x80, 0x2100, 790, 0, 0),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    for _ in range(count):
        cases.append((
            rng.choice((0, rng.getrandbits(32))),
            rng.randint(1, 0x100000),
            rng.getrandbits(32),
            rng.randint(1, 5000),
            rng.getrandbits(32),
            0 if rng.choice((True, False)) else rng.randint(1, 0x7FFFFFFF),
        ))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x40B3F0)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    state = {"events": [], "grow_ret": 0}

    def on_grow(e):
        state["events"].append((
            "grow",
            e.mu.reg_read(UC_X86_REG_ECX),
            e.mu.reg_read(UC_X86_REG_EDX),
            e.arg(0),
            e.arg(1),
            e.arg(2),
        ))
        return state["grow_ret"]

    def on_error(e):
        state["events"].append(("error", e.arg(0), e.arg(1), e.arg(2), e.arg(3)))
        return 0

    machine.hook(POOL_GROW, on_grow, 3)
    machine.hook(ERROR_REPORT, on_error, 0)

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for c in cases:
        ptr, size, file_ptr, line, unused, grow_ret = c
        state["events"].clear()
        state["grow_ret"] = grow_ret
        eax = machine.call(FUNC, file_ptr, line, unused, ecx=ptr, edx=size, limit=CALL_LIMIT)
        actuals.append((eax & 0xFFFFFFFF, tuple(state["events"])))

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
