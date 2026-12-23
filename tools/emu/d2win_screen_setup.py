#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_004f8fe0: Initialize D2Win screen palettes, window handler, and globals.

    cd tools/emu && .venv/bin/python d2win_screen_setup.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 004f8fe0
"""

import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x004F8FE0
FN_A = 0x00502C60
FN_B = 0x00502EF0
FN_C = 0x005070D0
FN_PALETTES = 0x00505550
FN_HWND = 0x004F59A0
FN_ADD_HANDLER = 0x00506DA0
FN_D = 0x004FB480
G_FLAG_A = 0x007D55D8
G_FLAG_B = 0x007D55EC
HANDLER_PTR = 0x0072DC48
CALL_LIMIT = 20000

CLAIMS = (
    "wrong_502ef0_arg",
    "wrong_506da0_msg_id",
    "wrong_506da0_handler",
    "wrong_4fb480_cl",
    "omit_zero_7d55ec",
    "return_zero",
)


def fixed_cases():
    # (hwnd_ret, init_d8, init_ec)
    return [
        (0x00120034, 0x11111111, 0x22222222),
        (0xAABBCCDD, 0xFFFFFFFF, 0xDEADBEEF),
        (0x00000000, 0x00000000, 0x00000001),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    return [
        (rng.getrandbits(32), rng.getrandbits(32), rng.getrandbits(32))
        for _ in range(count)
    ]


def model(hwnd_ret, init_d8, init_ec, defect=None):
    b_arg = 0 if defect == "wrong_502ef0_arg" else 1
    msg_id = 0x20 if defect == "wrong_506da0_msg_id" else 0x21
    h_ptr = (HANDLER_PTR + 4) if defect == "wrong_506da0_handler" else HANDLER_PTR
    cl_arg = 1 if defect == "wrong_4fb480_cl" else 0
    events = (
        ("a",),
        ("b", b_arg),
        ("c",),
        ("palettes",),
        ("hwnd",),
        ("add_handler", hwnd_ret & 0xFFFFFFFF, h_ptr, msg_id),
        ("d", cl_arg),
    )
    ret = 0 if defect == "return_zero" else 1
    ec_val = (init_ec & 0xFFFFFFFF) if defect == "omit_zero_7d55ec" else 0
    return (ret, 0, ec_val, events)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x4F8FE0)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    state = {"events": [], "hwnd": 0}

    def on_a(e):
        state["events"].append(("a",))
        return 0

    def on_b(e):
        state["events"].append(("b", e.mu.reg_read(UC_X86_REG_ECX) & 0xFFFFFFFF))
        return 0

    def on_c(e):
        state["events"].append(("c",))
        return 0

    def on_palettes(e):
        state["events"].append(("palettes",))
        return 0

    def on_hwnd(e):
        state["events"].append(("hwnd",))
        return state["hwnd"]

    def on_add_handler(e):
        ecx = e.mu.reg_read(UC_X86_REG_ECX) & 0xFFFFFFFF
        edx = e.mu.reg_read(UC_X86_REG_EDX) & 0xFFFFFFFF
        state["events"].append(("add_handler", ecx, edx, e.arg(0)))
        return 0

    def on_d(e):
        state["events"].append(("d", e.mu.reg_read(UC_X86_REG_ECX) & 0xFF))
        return 0

    machine.hook(FN_A, on_a, 0)
    machine.hook(FN_B, on_b, 0)
    machine.hook(FN_C, on_c, 0)
    machine.hook(FN_PALETTES, on_palettes, 0)
    machine.hook(FN_HWND, on_hwnd, 0)
    machine.hook(FN_ADD_HANDLER, on_add_handler, 1)
    machine.hook(FN_D, on_d, 0)

    cases = fixed_cases() + gen_cases(args.count, args.seed)
    actuals = []
    for hwnd_ret, init_d8, init_ec in cases:
        state["events"].clear()
        state["hwnd"] = hwnd_ret
        machine.w32(G_FLAG_A, init_d8)
        machine.w32(G_FLAG_B, init_ec)
        eax = machine.call(FUNC, limit=CALL_LIMIT)
        actuals.append((
            eax & 0xFFFFFFFF,
            machine.r32(G_FLAG_A),
            machine.r32(G_FLAG_B),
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
