#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_004dcf30: Wall2.cpp view teardown freeing +0xeaa8 and zeroing 4 fields.

    cd tools/emu && .venv/bin/python view_wall2_teardown.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 004dcf30
"""

import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x004DCF30
MEM_FREE = 0x0040B3C0
FILE_STR = 0x006DB9BC
LINE_NUM = 0x55
CALL_LIMIT = 20000

CLAIMS = (
    "skip_null_ptr_guard",
    "wrong_free_line",
    "skip_zero_eaa8",
    "skip_zero_eab0",
    "skip_zero_ea9c",
    "skip_zero_38",
)


def model(f_eaa8, f_eab0, f_ea9c, f_38, defect=None):
    events = []
    if f_eaa8 != 0 or defect == "skip_null_ptr_guard":
        line = (LINE_NUM + 1) if defect == "wrong_free_line" else LINE_NUM
        events.append(("free", f_eaa8 & 0xFFFFFFFF, FILE_STR, line, 0))
    n_eaa8 = (f_eaa8 & 0xFFFFFFFF) if defect == "skip_zero_eaa8" else 0
    n_eab0 = (f_eab0 & 0xFFFFFFFF) if defect == "skip_zero_eab0" else 0
    n_ea9c = (f_ea9c & 0xFFFFFFFF) if defect == "skip_zero_ea9c" else 0
    n_38 = (f_38 & 0xFFFFFFFF) if defect == "skip_zero_38" else 0
    return ((n_eaa8, n_eab0, n_ea9c, n_38), tuple(events))


def fixed_cases():
    return [
        (0, 0x11111111, 0x22222222, 0x33333333),
        (0x12345678, 0xAAAAAAAA, 0xBBBBBBBB, 0xCCCCCCCC),
        (0x00000001, 0, 0, 0),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    for _ in range(count):
        p = 0 if rng.randrange(3) == 0 else rng.getrandbits(32)
        cases.append((p, rng.getrandbits(32), rng.getrandbits(32), rng.getrandbits(32)))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x4DCF30)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    view = machine.alloc(0xEB00)
    state = {"events": []}

    def on_free(e):
        state["events"].append((
            "free",
            e.mu.reg_read(UC_X86_REG_ECX) & 0xFFFFFFFF,
            e.mu.reg_read(UC_X86_REG_EDX) & 0xFFFFFFFF,
            e.arg(0),
            e.arg(1),
        ))
        return 0

    machine.hook(MEM_FREE, on_free, 2)

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for f_eaa8, f_eab0, f_ea9c, f_38 in cases:
        machine.w32(view + 0xEAA8, f_eaa8 & 0xFFFFFFFF)
        machine.w32(view + 0xEAB0, f_eab0 & 0xFFFFFFFF)
        machine.w32(view + 0xEA9C, f_ea9c & 0xFFFFFFFF)
        machine.w32(view + 0x38, f_38 & 0xFFFFFFFF)
        state["events"].clear()
        machine.call(FUNC, ecx=view, limit=CALL_LIMIT)
        actuals.append((
            (
                machine.r32(view + 0xEAA8),
                machine.r32(view + 0xEAB0),
                machine.r32(view + 0xEA9C),
                machine.r32(view + 0x38),
            ),
            tuple(state["events"]),
        ))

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
