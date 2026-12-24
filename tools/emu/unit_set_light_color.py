#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_004609a0: Unpack 24-bit RGB colour (or default white) onto a player/monster unit light.

    cd tools/emu && .venv/bin/python unit_set_light_color.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 004609a0
"""

import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x004609A0
FN_SET_LIGHT = 0x00474390
CALL_LIMIT = 20000

CLAIMS = (
    "allow_type2",
    "reject_type1",
    "zero_rgb_passes_zero",
    "swap_r_and_b",
    "swap_g_and_b",
    "ignore_null_light",
)


def fixed_cases():
    return [
        (False, 0, 0x1000, 0x112233),
        (True, 0, 0, 0x112233),
        (True, 0, 0x12340000, 0),
        (True, 0, 0x12340000, 0x123456),
        (True, 1, 0x22340000, 0xAABBCC),
        (True, 2, 0x22340000, 0xAABBCC),
        (True, 3, 0x22340000, 0),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    return [
        (
            rng.random() < 0.85,
            rng.choice((0, 1, 2, 3, 4)),
            rng.choice((0, 0x30000000, 0x40000000)),
            rng.choice((0, rng.getrandbits(24), rng.getrandbits(32))),
        )
        for _ in range(count)
    ]


def model(has_unit, unit_type, light_ptr, rgb, defect=None):
    if not has_unit:
        return ()
    if defect == "allow_type2":
        ok_type = unit_type in (0, 1, 2)
    elif defect == "reject_type1":
        ok_type = unit_type == 0
    else:
        ok_type = unit_type in (0, 1)
    if not ok_type:
        return ()
    if defect != "ignore_null_light" and light_ptr == 0:
        return ()
    if rgb == 0:
        r = g = b = 0 if defect == "zero_rgb_passes_zero" else 0xFF
    else:
        r = (rgb >> 16) & 0xFF
        g = (rgb >> 8) & 0xFF
        b = rgb & 0xFF
    if defect == "swap_r_and_b":
        r, b = b, r
    elif defect == "swap_g_and_b":
        g, b = b, g
    return ((light_ptr, r, g, b),)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x4609A0)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    unit = machine.alloc(0x80)
    calls = []

    def h_set_light(e):
        light = e.mu.reg_read(UC_X86_REG_ECX)
        r = e.mu.reg_read(UC_X86_REG_EDX) & 0xFF
        g = e.arg(0) & 0xFF
        b = e.arg(1) & 0xFF
        calls.append((light, r, g, b))
        return 0

    machine.hook(FN_SET_LIGHT, h_set_light, 2)

    cases = fixed_cases() + gen_cases(args.count, args.seed)
    actuals = []
    for has_unit, unit_type, light_ptr, rgb in cases:
        calls.clear()
        if has_unit:
            machine.w32(unit, unit_type)
            machine.w32(unit + 0x64, light_ptr)
        machine.call(FUNC, ecx=unit if has_unit else 0, edx=rgb, limit=CALL_LIMIT)
        actuals.append(tuple(calls))

    for idx, (c, act) in enumerate(zip(cases, actuals, strict=True)):
        exp = model(*c)
        assert act == exp, f"case {idx} mismatch: actual={act} expected={exp}"

    print(f"OK: {len(cases)} cases")
    if args.mutation_check:
        for defect in CLAIMS:
            caught = any(
                act != model(*c, defect=defect)
                for c, act in zip(cases, actuals, strict=True)
            )
            assert caught, f"mutation not caught: {defect}"
        print(f"MUTATION-CHECK OK: {len(CLAIMS)}/{len(CLAIMS)} caught")


if __name__ == "__main__":
    main()
