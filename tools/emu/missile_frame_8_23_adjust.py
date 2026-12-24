#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_004d6590: Adjust missile vertical acceleration and frame on frames 8 and 0x23.

    cd tools/emu && .venv/bin/python missile_frame_8_23_adjust.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 004d6590
"""

import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x004D6590
GET_FRAME = 0x0064A3B0
SET_ACCEL = 0x004DA250
SET_FRAME = 0x00621780
TAIL_STEP = 0x004D30C0
CALL_LIMIT = 20000

CLAIMS = (
    "wrong_frame_8",
    "wrong_frame_23",
    "wrong_accel_val",
    "logical_shr_frame8",
    "no_double_frame23",
    "skip_tail_call",
)


def s16(v):
    v &= 0xFFFF
    return v - 0x10000 if v >= 0x8000 else v


def model(unit_ptr, frame, val4c, defect=None):
    events = [("get_frame", unit_ptr)]
    f8 = 7 if defect == "wrong_frame_8" else 8
    f23 = 0x22 if defect == "wrong_frame_23" else 0x23
    sv = s16(val4c)
    if frame == f8:
        accel = 0x200 if defect == "wrong_accel_val" else 0x100
        events.append(("accel", unit_ptr, 0, 0, accel, 0))
        if defect == "logical_shr_frame8":
            shifted = (sv & 0xFFFFFFFF) >> 1
        else:
            shifted = (sv >> 1) & 0xFFFFFFFF
        events.append(("set_frame", unit_ptr, shifted))
    elif frame == f23:
        doubled = (sv if defect == "no_double_frame23" else (sv * 2)) & 0xFFFFFFFF
        events.append(("set_frame", unit_ptr, doubled))
    if defect != "skip_tail_call":
        events.append(("tail", unit_ptr))
    return tuple(events)


def fixed_cases(unit_ptr):
    return [
        (unit_ptr, 0, 100),
        (unit_ptr, 8, 100),
        (unit_ptr, 8, -20),
        (unit_ptr, 0x23, 50),
        (unit_ptr, 0x23, -15),
        (unit_ptr, 7, 40),
        (unit_ptr, 0x22, 40),
    ]


def gen_cases(count, seed, unit_ptr):
    rng = random.Random(seed)
    cases = list(fixed_cases(unit_ptr))
    for _ in range(count):
        frame = rng.choice((0, 7, 8, 8, 9, 0x22, 0x23, 0x23, 0x24))
        val4c = rng.randint(-32768, 32767)
        cases.append((unit_ptr, frame, val4c))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x4D6590)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    unit = machine.alloc(0x60)
    state = {"frame": 0, "events": []}

    def hook_get_frame(e):
        state["events"].append(("get_frame", e.arg(0)))
        return state["frame"]

    def hook_accel(e):
        state["events"].append(("accel", e.arg(0), e.arg(1), e.arg(2), e.arg(3), e.arg(4)))
        return 0

    def hook_set_frame(e):
        state["events"].append(("set_frame", e.arg(0), e.arg(1)))
        return 0

    def hook_tail(e):
        state["events"].append(("tail", e.mu.reg_read(UC_X86_REG_ECX)))
        return 0

    machine.hook(GET_FRAME, hook_get_frame, 1)
    machine.hook(SET_ACCEL, hook_accel, 5)
    machine.hook(SET_FRAME, hook_set_frame, 2)
    machine.hook(TAIL_STEP, hook_tail, 0)

    cases = gen_cases(args.count, args.seed, unit)
    actuals = []
    for _u, frame, val4c in cases:
        state["frame"] = frame
        state["events"].clear()
        machine.w32(unit + 0x4C, val4c & 0xFFFF)
        machine.call(FUNC, ecx=unit, limit=CALL_LIMIT)
        actuals.append(tuple(state["events"]))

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
