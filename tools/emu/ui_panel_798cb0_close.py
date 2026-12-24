#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_00444e20: Close 4 UI controls (0x798cbc/b0/b4/b8), zero 0x798cc0, call FUN_004fa450, return 1.

    cd tools/emu && .venv/bin/python ui_panel_798cb0_close.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 00444e20
"""

import argparse
import hashlib
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x00444E20
FN_CTRL_FREE = 0x004F95C0
FN_PANEL_FREE = 0x004FA450
G_ZERO = 0x00798CC0
G_HANDLE = 0x0077B080
CALL_LIMIT = 20000

CLAIMS = (
    "swap_first_two_closes",
    "skip_fourth_close",
    "skip_zero_798cc0",
    "skip_final_call",
    "return_zero",
    "pass_zero_to_final_call",
)


def model(init_cc0, handle_val, defect=None):
    addrs = [0x00798CBC, 0x00798CB0, 0x00798CB4, 0x00798CB8]
    if defect == "swap_first_two_closes":
        addrs[0], addrs[1] = addrs[1], addrs[0]
    elif defect == "skip_fourth_close":
        addrs.pop()
    events = [("ctrl", a) for a in addrs]
    if defect != "skip_final_call":
        arg = 0 if defect == "pass_zero_to_final_call" else (handle_val & 0xFFFFFFFF)
        events.append(("panel", arg))
    out_cc0 = (init_cc0 & 0xFFFFFFFF) if defect == "skip_zero_798cc0" else 0
    ret = 0 if defect == "return_zero" else 1
    return (ret, out_cc0, tuple(events))


def fixed_cases():
    return [
        (0x12345678, 0xABCDEF01),
        (1, 0x55555555),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    for _ in range(count):
        cases.append((rng.getrandbits(32) | 1, rng.getrandbits(32) | 1))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=20)
    ap.add_argument("--seed", type=int, default=0x444E20)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    events = []

    def h_ctrl(e):
        events.append(("ctrl", e.arg(0)))
        return 0

    def h_panel(e):
        events.append(("panel", e.arg(0)))
        return 0

    machine.hook(FN_CTRL_FREE, h_ctrl, 1)
    machine.hook(FN_PANEL_FREE, h_panel, 1)

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for init_cc0, handle_val in cases:
        machine.w32(G_ZERO, init_cc0)
        machine.w32(G_HANDLE, handle_val)
        events.clear()
        eax = machine.call(FUNC, limit=CALL_LIMIT)
        actuals.append((eax & 0xFFFFFFFF, machine.r32(G_ZERO), tuple(events)))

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
