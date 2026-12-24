#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_0047d2b0: Apply contrast slider value, save to settings, and update renderer.

    cd tools/emu && .venv/bin/python menu_contrast_slider_apply.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 0047d2b0
"""

import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_ECX, UC_X86_REG_EDX

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x0047D2B0
SLIDER_SCALE = 0x0047CD00
REG_WRITE = 0x004150E0
RENDERER_SET_OPTION = 0x004F52B0
RENDERER_SET_GAMMA = 0x004F5230
STR_APP = 0x006CC8B8
STR_CONTRAST = 0x006D73DC
SLIDER_MAX = 0x64
OPT_CONTRAST = 0x0B
CALL_LIMIT = 20000

CLAIMS = (
    "wrong_slider_max",
    "wrong_reg_key",
    "skip_reg_write",
    "wrong_option_id",
    "wrong_widget_offset",
    "wrong_gamma_arg",
)


def fixed_cases():
    return [
        (0, 0, 0x11111111),
        (50, 49, 0x22222222),
        (100, 99, 0x33333333),
        (0xFFFFFFFF, 0x12345678, 0x87654321),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    return [
        (rng.getrandbits(32), rng.getrandbits(32), rng.getrandbits(32))
        for _ in range(count)
    ]


def model(scaled_ret, val_124, val_120, defect=None):
    smax = 0x63 if defect == "wrong_slider_max" else SLIDER_MAX
    events = [("scale", smax, 0, True)]
    if defect != "skip_reg_write":
        key = 0 if defect == "wrong_reg_key" else STR_CONTRAST
        events.append(("reg", STR_APP, key, 0, scaled_ret & 0xFFFFFFFF))
    opt = 0x0C if defect == "wrong_option_id" else OPT_CONTRAST
    wval = val_120 if defect == "wrong_widget_offset" else val_124
    events.append(("opt", opt, wval & 0xFFFFFFFF))
    garg = 1 if defect == "wrong_gamma_arg" else 0
    events.append(("gamma", garg))
    return tuple(events)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x47D2B0)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    widget = machine.alloc(0x140)
    state = {"events": [], "scaled_ret": 0}

    def on_scale(e):
        eax = e.mu.reg_read(UC_X86_REG_EAX)
        ecx = e.mu.reg_read(UC_X86_REG_ECX)
        edx = e.mu.reg_read(UC_X86_REG_EDX)
        state["events"].append(("scale", eax, ecx, edx == widget))
        return state["scaled_ret"]

    def on_reg(e):
        state["events"].append(("reg", e.arg(0), e.arg(1), e.arg(2), e.arg(3)))
        return 0

    def on_opt(e):
        ecx = e.mu.reg_read(UC_X86_REG_ECX)
        edx = e.mu.reg_read(UC_X86_REG_EDX)
        state["events"].append(("opt", ecx, edx))
        return 0

    def on_gamma(e):
        state["events"].append(("gamma", e.arg(0)))
        return 0

    machine.hook(SLIDER_SCALE, on_scale, 0)
    machine.hook(REG_WRITE, on_reg, 4)
    machine.hook(RENDERER_SET_OPTION, on_opt, 0)
    machine.hook(RENDERER_SET_GAMMA, on_gamma, 1)

    widget_view = machine.view("menu_row", widget)
    cases = fixed_cases() + gen_cases(args.count, args.seed)
    actuals = []
    for scaled_ret, val_124, val_120 in cases:
        widget_view.limit = val_120
        widget_view.value = val_124
        state["events"].clear()
        state["scaled_ret"] = scaled_ret
        machine.call(FUNC, ecx=widget, limit=CALL_LIMIT)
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
