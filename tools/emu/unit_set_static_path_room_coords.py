#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_005536e0: Store unit static-path coordinates and room rect offsets into unit+0x14.

    cd tools/emu && .venv/bin/python unit_set_static_path_room_coords.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 005536e0
"""

import argparse
import hashlib
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x005536E0
ROOM_COORDS = 0x00619730
CALL_LIMIT = 20000

CLAIMS = (
    "swap_xy_args",
    "wrong_x_offset",
    "wrong_y_offset",
    "skip_room_coords_call",
    "wrong_rect_10_offset",
    "swap_rect_10_14",
)


def fixed_cases():
    return [
        (0x100, 10, 20, 30, 40),
        (0x200, 0x11111111, 0x22222222, 0x33333333, 0x44444444),
        (0x300, 0, 0xFFFFFFFF, 0x80000000, 1),
        (0x400, 5, 6, 7, 8),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    return [
        (
            rng.getrandbits(32),
            rng.getrandbits(32),
            rng.getrandbits(32),
            rng.getrandbits(32),
            rng.getrandbits(32),
        )
        for _ in range(count)
    ]


def model(room, x, y, r10, r14, defect=None):
    x32, y32 = x & 0xFFFFFFFF, y & 0xFFFFFFFF
    a10, a14 = r10 & 0xFFFFFFFF, r14 & 0xFFFFFFFF
    if defect == "swap_xy_args":
        x32, y32 = y32, x32
    f20 = 0 if defect == "wrong_x_offset" else x32
    f24 = 0 if defect == "wrong_y_offset" else y32
    called = () if defect == "skip_room_coords_call" else (room & 0xFFFFFFFF,)
    if defect == "swap_rect_10_14":
        f18, f1c = a14, a10
    elif defect == "wrong_rect_10_offset":
        f18, f1c = 0, a14
    else:
        f18, f1c = a10, a14
    return (called, f18, f1c, f20, f24)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x5536E0)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    unit = machine.alloc(0x40)
    udata = machine.alloc(0x40)
    machine.w32(unit + 0x14, udata)
    state = {"called": [], "r10": 0, "r14": 0}

    def on_coords(e):
        state["called"].append(e.arg(0))
        rect = e.arg(1)
        e.w32(rect + 0x00, 0xDEAD0000)
        e.w32(rect + 0x04, 0xDEAD0004)
        e.w32(rect + 0x08, 0xDEAD0008)
        e.w32(rect + 0x0C, 0xDEAD000C)
        e.w32(rect + 0x10, state["r10"])
        e.w32(rect + 0x14, state["r14"])
        return 0

    machine.hook(ROOM_COORDS, on_coords, 2)

    cases = fixed_cases() + gen_cases(args.count, args.seed)
    actuals = []
    for room, x, y, r10, r14 in cases:
        for off in (0x18, 0x1C, 0x20, 0x24):
            machine.w32(udata + off, 0)
        state["called"].clear()
        state["r10"] = r10
        state["r14"] = r14
        machine.call(FUNC, x, y, ecx=unit, edx=room, limit=CALL_LIMIT)
        actuals.append((
            tuple(state["called"]),
            machine.r32(udata + 0x18),
            machine.r32(udata + 0x1C),
            machine.r32(udata + 0x20),
            machine.r32(udata + 0x24),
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
