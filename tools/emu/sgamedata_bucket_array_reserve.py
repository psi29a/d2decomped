#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_00450040: Reserve capacity in SGAMEDATA bucket array.

    cd tools/emu && .venv/bin/python sgamedata_bucket_array_reserve.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 00450040
"""

import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x00450040
FN_STEP = 0x0044DF30
FN_REALLOC = 0x0044FE10
CALL_LIMIT = 20000

CLAIMS = (
    "strict_less_threshold",
    "ignore_round_flag",
    "always_call_step_helper",
    "skip_round_when_step_nonzero",
    "round_up_even_when_aligned",
    "omit_current_size_add",
)


def fixed_cases():
    return [
        (10, 4, 4, 6, 1, 8),
        (10, 4, 4, 7, 1, 8),
        (10, 4, 4, 7, 0, 8),
        (10, 4, 0, 7, 1, 8),
        (10, 4, 8, 12, 1, 8),
        (0, 0, 0, 1, 1, 4),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    return [
        (
            rng.randint(0, 64),
            rng.randint(0, 32),
            rng.choice((0, 0, 4, 8, 16)),
            rng.randint(0, 40),
            rng.choice((0, 1)),
            rng.choice((1, 2, 4, 8, 16)),
        )
        for _ in range(count)
    ]


def model(cap, used, step_field, add_count, round_flag, helper_step, defect=None):
    needed = add_count if defect == "omit_current_size_add" else ((add_count + used) & 0xFFFFFFFF)
    fits = (needed < cap) if defect == "strict_less_threshold" else (needed <= cap)
    if fits:
        return ()
    events = []
    if round_flag != 0 and defect != "ignore_round_flag":
        step = step_field
        if step == 0 or defect == "always_call_step_helper":
            events.append(("step", needed))
            step = helper_step
        if not (defect == "skip_round_when_step_nonzero" and step_field != 0):
            rem = needed % step
            if rem != 0 or defect == "round_up_even_when_aligned":
                needed = (needed + (step - rem)) & 0xFFFFFFFF
    events.append(("realloc", needed))
    return tuple(events)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x00450040)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    arr = machine.alloc(0x20)
    state = {"events": [], "helper_step": 8}

    def on_step(e):
        assert e.mu.reg_read(UC_X86_REG_ECX) == arr
        state["events"].append(("step", e.arg(0)))
        return state["helper_step"]

    def on_realloc(e):
        assert e.mu.reg_read(UC_X86_REG_ECX) == arr
        state["events"].append(("realloc", e.arg(0)))
        return 0

    machine.hook(FN_STEP, on_step, 1)
    machine.hook(FN_REALLOC, on_realloc, 1)

    cases = fixed_cases() + gen_cases(args.count, args.seed)
    actuals = []
    for cap, used, step_field, add_count, round_flag, helper_step in cases:
        state["events"] = []
        state["helper_step"] = helper_step
        machine.w32(arr + 0, cap)
        machine.w32(arr + 4, used)
        machine.w32(arr + 12, step_field)
        machine.call(FUNC, add_count, round_flag, ecx=arr, limit=CALL_LIMIT)
        act = tuple(state["events"])
        actuals.append(act)
        exp = model(cap, used, step_field, add_count, round_flag, helper_step)
        assert act == exp, f"mismatch {(cap, used, step_field, add_count, round_flag)}: got {act}, exp {exp}"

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
