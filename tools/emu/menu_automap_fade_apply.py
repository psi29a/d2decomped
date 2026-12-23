#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_0047d3f0: Clamp and apply AutoMapFade menu option, then persist to settings.

    cd tools/emu && .venv/bin/python menu_automap_fade_apply.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 0047d3f0
"""

import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x0047D3F0
AUTOMAP_FADE_SET = 0x004576F0
REG_WRITE = 0x004150E0
STR_APP = 0x006CC8B8
STR_AUTOMAP_FADE = 0x006D66A0
MAX_FADE = 4
CALL_LIMIT = 20000

CLAIMS = (
    "off_by_one_clamp",
    "signed_clamp",
    "no_writeback_clamp",
    "skip_fade_set",
    "wrong_reg_key",
    "pass_unclamped_to_reg",
)


def s32(v):
    v &= 0xFFFFFFFF
    return v - 0x100000000 if (v & 0x80000000) else v


def fixed_cases():
    return [0, 1, 3, 4, 5, 0xFFFFFFFF, 0x80000000]


def gen_cases(count, seed):
    rng = random.Random(seed)
    return [rng.choice((0, 1, 2, 3, 4, 5, 0xFFFFFFFF, rng.getrandbits(32))) for _ in range(count)]


def model(val, defect=None):
    uval = val & 0xFFFFFFFF
    if defect == "off_by_one_clamp":
        clamped = 0 if uval >= MAX_FADE else uval
    elif defect == "signed_clamp":
        clamped = 0 if s32(uval) > MAX_FADE else uval
    else:
        clamped = 0 if uval > MAX_FADE else uval

    stored = uval if defect == "no_writeback_clamp" else clamped
    events = []
    if defect != "skip_fade_set":
        events.append(("fade", clamped))
    key = 0 if defect == "wrong_reg_key" else STR_AUTOMAP_FADE
    reg_val = uval if defect == "pass_unclamped_to_reg" else clamped
    events.append(("reg", STR_APP, key, 0, reg_val))
    return (stored, tuple(events))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x47D3F0)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    widget = machine.alloc(0x140)
    events = []

    def on_fade(e):
        events.append(("fade", e.mu.reg_read(UC_X86_REG_ECX)))
        return 0

    def on_reg(e):
        events.append(("reg", e.arg(0), e.arg(1), e.arg(2), e.arg(3)))
        return 0

    machine.hook(AUTOMAP_FADE_SET, on_fade, 0)
    machine.hook(REG_WRITE, on_reg, 4)

    widget_view = machine.view("menu_row", widget)
    cases = fixed_cases() + gen_cases(args.count, args.seed)
    actuals = []
    for val in cases:
        widget_view.value = val
        events.clear()
        machine.call(FUNC, ecx=widget, limit=CALL_LIMIT)
        actuals.append((widget_view.value, tuple(events)))

    for idx, (c, act) in enumerate(zip(cases, actuals, strict=True)):
        exp = model(c)
        assert act == exp, f"case {idx} mismatch: actual={act} expected={exp}"

    if args.mutation_check:
        for defect in CLAIMS:
            caught = any(
                act != model(c, defect=defect)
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
