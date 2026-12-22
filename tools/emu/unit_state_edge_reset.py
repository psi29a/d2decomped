#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_004d9ad0: Reset unit overlays, mode edge, and animation-position field +0x44.

    cd tools/emu && .venv/bin/python unit_state_edge_reset.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 004d9ad0
"""

import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x004D9AD0
FN_PRE = 0x0046F000
FN_OVERLAY = 0x00480E70
FN_POST = 0x00470610
FN_RESET_A = 0x00624390
FN_RESET_B = 0x00620210
CALL_LIMIT = 20000

CLAIMS = (
    "skip_mode_12_early_ret",
    "wrong_early_ret_mode",
    "call_overlay_on_type_2",
    "skip_overlay_on_type_1",
    "wrong_post_edx",
    "omit_field_44_zero",
)


def fixed_cases():
    # (unit_type, mode, init_44)
    return [
        (0, 0x12, 0x12345678),
        (0, 0x11, 0x12345678),
        (0, 0x00, 0xAABBCCDD),
        (1, 0x12, 0x11223344),
        (1, 0x05, 0x55667788),
        (2, 0x12, 0x99AABBCC),
        (3, 0x01, 0xDEADBEEF),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    return [
        (
            rng.choice((0, 1, 2, 3, 4, 5)),
            rng.choice((0, 1, 0x11, 0x12, 0x13)),
            rng.getrandbits(32),
        )
        for _ in range(count)
    ]


def model(unit_addr, utype, mode, init_44, defect=None):
    events = [("pre", unit_addr)]
    early_mode = 0x11 if defect == "wrong_early_ret_mode" else 0x12
    if utype == 0:
        if mode == early_mode and defect != "skip_mode_12_early_ret":
            return (init_44 & 0xFFFFFFFF, tuple(events))
        events.append(("overlay", unit_addr, 1))
    elif utype == 1:
        if defect != "skip_overlay_on_type_1":
            events.append(("overlay", unit_addr, 1))
    elif defect == "call_overlay_on_type_2" and utype == 2:
        events.append(("overlay", unit_addr, 1))
    post_edx = 0 if defect == "wrong_post_edx" else 1
    events.append(("post", unit_addr, post_edx))
    events.append(("reset_a", unit_addr))
    f44 = (init_44 & 0xFFFFFFFF) if defect == "omit_field_44_zero" else 0
    events.append(("reset_b", unit_addr, 0))
    return (f44, tuple(events))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x4D9AD0)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    unit = machine.alloc(0x60)
    events = []

    def on_pre(e):
        events.append(("pre", e.mu.reg_read(UC_X86_REG_ECX) & 0xFFFFFFFF))
        return 0

    def on_overlay(e):
        ecx = e.mu.reg_read(UC_X86_REG_ECX) & 0xFFFFFFFF
        edx = e.mu.reg_read(UC_X86_REG_EDX) & 0xFFFFFFFF
        events.append(("overlay", ecx, edx))
        return 0

    def on_post(e):
        ecx = e.mu.reg_read(UC_X86_REG_ECX) & 0xFFFFFFFF
        edx = e.mu.reg_read(UC_X86_REG_EDX) & 0xFFFFFFFF
        events.append(("post", ecx, edx))
        return 0

    def on_reset_a(e):
        events.append(("reset_a", e.arg(0)))
        return 0

    def on_reset_b(e):
        events.append(("reset_b", e.arg(0), e.arg(1)))
        return 0

    machine.hook(FN_PRE, on_pre, 0)
    machine.hook(FN_OVERLAY, on_overlay, 0)
    machine.hook(FN_POST, on_post, 0)
    machine.hook(FN_RESET_A, on_reset_a, 1)
    machine.hook(FN_RESET_B, on_reset_b, 2)

    cases = fixed_cases() + gen_cases(args.count, args.seed)
    actuals = []
    for utype, mode, init_44 in cases:
        events.clear()
        machine.w32(unit + 0x00, utype)
        machine.w32(unit + 0x10, mode)
        machine.w32(unit + 0x44, init_44)
        machine.call(FUNC, regs={"esi": unit}, limit=CALL_LIMIT)
        actuals.append((machine.r32(unit + 0x44), tuple(events)))

    for idx, (c, act) in enumerate(zip(cases, actuals, strict=True)):
        exp = model(unit, *c)
        assert act == exp, f"case {idx} mismatch: actual={act} expected={exp}"

    if args.mutation_check:
        for defect in CLAIMS:
            caught = any(
                act != model(unit, *c, defect=defect)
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
