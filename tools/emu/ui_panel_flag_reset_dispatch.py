#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_004a0880: Branch on DAT_007bf20a, call FUN_00453ae0, and clear DAT_007bf20a.

    cd tools/emu && .venv/bin/python ui_panel_flag_reset_dispatch.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 004a0880
"""

import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x004A0880
BRANCH_NZ = 0x004B3D10
BRANCH_Z = 0x0049F960
COMMON_TAIL = 0x00453AE0
G_ARG = 0x007BF202
G_FLAG = 0x007BF20A
CALL_LIMIT = 20000

CLAIMS = (
    "invert_flag_branch",
    "wrong_ecx_on_nz",
    "skip_common_on_nz",
    "skip_common_on_z",
    "skip_clear_flag_on_nz",
    "swap_call_order",
)


def model(flag_in, arg_val, defect=None):
    events = []
    take_nz = (flag_in == 0) if defect == "invert_flag_branch" else (flag_in != 0)
    if take_nz:
        ecx_val = 0 if defect == "wrong_ecx_on_nz" else arg_val
        first = ("nz", ecx_val)
        if defect == "swap_call_order":
            events.append(("common",))
            events.append(first)
        else:
            events.append(first)
            if defect != "skip_common_on_nz":
                events.append(("common",))
        flag_out = flag_in if defect == "skip_clear_flag_on_nz" else 0
    else:
        first = ("z",)
        if defect == "swap_call_order":
            events.append(("common",))
            events.append(first)
        else:
            events.append(first)
            if defect != "skip_common_on_z":
                events.append(("common",))
        flag_out = 0
    return (flag_out, tuple(events))


def fixed_cases():
    return [
        (0, 0x11223344),
        (1, 0x11223344),
        (2, 0xDEADBEEF),
        (0xFFFFFFFF, 0x00000001),
        (0, 0x00000000),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    for _ in range(count):
        cases.append((rng.choice((0, 0, 1, 2, rng.getrandbits(32))), rng.getrandbits(32)))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x4A0880)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    state = {"events": []}

    def on_nz(e):
        state["events"].append(("nz", e.mu.reg_read(UC_X86_REG_ECX)))
        return 0

    def on_z(e):
        state["events"].append(("z",))
        return 0

    def on_common(e):
        state["events"].append(("common",))
        return 0

    machine.hook(BRANCH_NZ, on_nz, 0)
    machine.hook(BRANCH_Z, on_z, 0)
    machine.hook(COMMON_TAIL, on_common, 0)

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for flag_in, arg_val in cases:
        machine.w32(G_FLAG, flag_in)
        machine.w32(G_ARG, arg_val)
        state["events"].clear()
        machine.call(FUNC, limit=CALL_LIMIT)
        actuals.append((machine.r32(G_FLAG), tuple(state["events"])))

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
