#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_004d7fc0: Missile z-bounds check dispatching to step or despawn.

    cd tools/emu && .venv/bin/python missile_z_bounds_dispatch.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 004d7fc0
"""

import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x004D7FC0
GET_HEIGHT = 0x0064A730
GET_TARGET_Y = 0x0064A780
GET_MOTION_Z = 0x004DA150
KEEP_STEP = 0x004D30C0
DESPAWN = 0x004CD390
CALL_LIMIT = 20000

CLAIMS = (
    "skip_negate_lower_bound",
    "strict_lower_bound",
    "strict_upper_bound",
    "unsigned_compare",
    "swap_tail_targets",
    "ignore_upper_bound",
)


def s32(v):
    v &= 0xFFFFFFFF
    return v - 0x100000000 if (v & 0x80000000) else v


def model(missile, height, target_y, z, keep_ret, despawn_ret, defect=None):
    events = [
        ("height", missile),
        ("target_y", missile),
        ("motion_z", missile),
    ]
    lo_u = height & 0xFFFFFFFF if defect == "skip_negate_lower_bound" else (-height) & 0xFFFFFFFF
    hi_u = target_y & 0xFFFFFFFF
    z_u = z & 0xFFFFFFFF
    if defect == "unsigned_compare":
        too_low = z_u < lo_u
        too_high = z_u > hi_u
    else:
        lo_s = s32(lo_u)
        hi_s = s32(hi_u)
        z_s = s32(z_u)
        too_low = (z_s <= lo_s) if defect == "strict_lower_bound" else (z_s < lo_s)
        too_high = False if defect == "ignore_upper_bound" else (
            (z_s >= hi_s) if defect == "strict_upper_bound" else (z_s > hi_s)
        )
    despawn = too_low or too_high
    if defect == "swap_tail_targets":
        despawn = not despawn
    if despawn:
        events.append(("despawn", missile))
        return (despawn_ret, tuple(events))
    events.append(("keep", missile))
    return (keep_ret, tuple(events))


def fixed_cases():
    return [
        (0x1000, 10, 20, -10, 0x11, 0x22),
        (0x1000, 10, 20, -11, 0x11, 0x22),
        (0x1000, 10, 20, 20, 0x11, 0x22),
        (0x1000, 10, 20, 21, 0x11, 0x22),
        (0x1000, 10, 20, 0, 0x11, 0x22),
        (0x1000, 10, 20, -5, 0x11, 0x22),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    for _ in range(count):
        h = rng.randint(-50, 100)
        ty = rng.randint(-50, 100)
        z = rng.randint(-120, 120)
        cases.append((
            rng.randint(0x1000, 0x7FFF0000),
            h & 0xFFFFFFFF,
            ty & 0xFFFFFFFF,
            z & 0xFFFFFFFF,
            rng.getrandbits(32),
            rng.getrandbits(32),
        ))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x4D7FC0)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    state = {"events": [], "h": 0, "ty": 0, "z": 0, "keep_ret": 0, "despawn_ret": 0}

    def on_h(e):
        state["events"].append(("height", e.arg(0)))
        return state["h"]

    def on_ty(e):
        state["events"].append(("target_y", e.arg(0)))
        return state["ty"]

    def on_z(e):
        state["events"].append(("motion_z", e.arg(0)))
        return state["z"]

    def on_keep(e):
        state["events"].append(("keep", e.mu.reg_read(UC_X86_REG_ECX)))
        return state["keep_ret"]

    def on_despawn(e):
        state["events"].append(("despawn", e.mu.reg_read(UC_X86_REG_ECX)))
        return state["despawn_ret"]

    machine.hook(GET_HEIGHT, on_h, 1)
    machine.hook(GET_TARGET_Y, on_ty, 1)
    machine.hook(GET_MOTION_Z, on_z, 1)
    machine.hook(KEEP_STEP, on_keep, 0)
    machine.hook(DESPAWN, on_despawn, 0)

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for c in cases:
        missile, h, ty, z, keep_ret, despawn_ret = c
        state["events"].clear()
        state["h"] = h & 0xFFFFFFFF
        state["ty"] = ty & 0xFFFFFFFF
        state["z"] = z & 0xFFFFFFFF
        state["keep_ret"] = keep_ret
        state["despawn_ret"] = despawn_ret
        eax = machine.call(FUNC, ecx=missile, limit=CALL_LIMIT)
        actuals.append((eax & 0xFFFFFFFF, tuple(state["events"])))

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
