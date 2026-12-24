#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_00517df5: Cleanup funclet releasing up to four Win32 cert/crypt handles from EBP frame.

    cd tools/emu && .venv/bin/python cert_verify_cleanup_funclet.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 00517df5
"""

import argparse
import hashlib
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x00517DF5
IAT_2C = 0x006CC37C
IAT_28 = 0x006CC058
IAT_30 = 0x006CC068
IAT_24 = 0x006CC06C
STUB_2C = 0x00401000
STUB_28 = 0x00401008
STUB_30 = 0x00401010
STUB_24 = 0x00401018
CALL_LIMIT = 20000

CLAIMS = (
    "skip_slot_2c",
    "skip_slot_28",
    "skip_slot_30",
    "skip_slot_24",
    "swap_order_2c_28",
    "wrong_second_arg_30",
)


def model(sentinel, v2c, v28, v30, v24, defect=None):
    events = []
    first = [("2c", v2c)] if (v2c != sentinel and defect != "skip_slot_2c") else []
    second = [("28", v28)] if (v28 != sentinel and defect != "skip_slot_28") else []
    if defect == "swap_order_2c_28":
        events.extend(second)
        events.extend(first)
    else:
        events.extend(first)
        events.extend(second)
    if v30 != sentinel and defect != "skip_slot_30":
        arg2 = (sentinel ^ 1) if defect == "wrong_second_arg_30" else sentinel
        events.append(("30", v30, arg2))
    if v24 != sentinel and defect != "skip_slot_24":
        events.append(("24", v24))
    return tuple(events)


def fixed_cases():
    return [
        (0, 0, 0, 0, 0),
        (0, 0x10, 0x20, 0x30, 0x40),
        (0, 0x10, 0, 0, 0),
        (0, 0, 0x20, 0, 0),
        (0, 0, 0, 0x30, 0),
        (0, 0, 0, 0, 0x40),
        (0x99, 0x99, 0x20, 0x30, 0x99),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    for _ in range(count):
        s = rng.choice((0, 0, 0x55))
        vals = [s if rng.choice((True, False)) else rng.randint(1, 0x7FFFFFFF) for _ in range(4)]
        cases.append((s, vals[0], vals[1], vals[2], vals[3]))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x517DF5)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    frame_mem = machine.alloc(0x80)
    frame_ebp = frame_mem + 0x40
    events = []

    machine.w32(IAT_2C, STUB_2C)
    machine.w32(IAT_28, STUB_28)
    machine.w32(IAT_30, STUB_30)
    machine.w32(IAT_24, STUB_24)

    machine.hook(STUB_2C, lambda e: (events.append(("2c", e.arg(0))), 0)[1], 1)
    machine.hook(STUB_28, lambda e: (events.append(("28", e.arg(0))), 1)[1], 1)
    machine.hook(STUB_30, lambda e: (events.append(("30", e.arg(0), e.arg(1))), 1)[1], 2)
    machine.hook(STUB_24, lambda e: (events.append(("24", e.arg(0))), 1)[1], 1)

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for s, v2c, v28, v30, v24 in cases:
        machine.w32(frame_ebp - 0x2C, v2c)
        machine.w32(frame_ebp - 0x28, v28)
        machine.w32(frame_ebp - 0x30, v30)
        machine.w32(frame_ebp - 0x24, v24)
        events.clear()
        machine.call(FUNC, regs={"ebp": frame_ebp, "ebx": s}, limit=CALL_LIMIT)
        actuals.append(tuple(events))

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
