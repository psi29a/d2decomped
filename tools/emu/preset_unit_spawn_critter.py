#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_004667f0: Spawn a critter from a room preset-unit record via FUN_00619730 and critter_make.

    cd tools/emu && .venv/bin/python preset_unit_spawn_critter.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 004667f0
"""

import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x004667F0
ROOM_COORDS = 0x00619730
CRITTER_MAKE = 0x00466730
CALL_LIMIT = 20000

CLAIMS = (
    "skip_room_x_add",
    "skip_room_y_add",
    "swap_room_xy",
    "wrong_ecx_offset",
    "swap_stack_args_1_2",
    "ignore_return",
)


def model(room, room_x, room_y, f00, f04, f08, f14, f18, critter_ret, defect=None):
    if defect == "skip_room_x_add":
        wx = f08 & 0xFFFFFFFF
        wy = (f18 + room_y) & 0xFFFFFFFF
    elif defect == "skip_room_y_add":
        wx = (f08 + room_x) & 0xFFFFFFFF
        wy = f18 & 0xFFFFFFFF
    elif defect == "swap_room_xy":
        wx = (f08 + room_y) & 0xFFFFFFFF
        wy = (f18 + room_x) & 0xFFFFFFFF
    else:
        wx = (f08 + room_x) & 0xFFFFFFFF
        wy = (f18 + room_y) & 0xFFFFFFFF

    ecx = f00 if defect == "wrong_ecx_offset" else f04
    a1, a2 = (f00, f14) if defect == "swap_stack_args_1_2" else (f14, f00)
    ret = 0 if defect == "ignore_return" else (critter_ret & 0xFFFFFFFF)
    return (ret, (room, (ecx & 0xFFFFFFFF, wx, wy, a1 & 0xFFFFFFFF, a2 & 0xFFFFFFFF)))


def fixed_cases():
    return [
        (0x1000, 100, 200, 1, 2, 3, 4, 5, 0xCAFEBABE),
        (0x2000, 0xFFFF0010, 0x00000100, 0x11, 0x22, 0x33, 0x44, 0x55, 0x1),
        (0x3000, 50, 75, 0xA, 0xB, 0, 0xC, 0, 0),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    for _ in range(count):
        cases.append((
            rng.getrandbits(32),
            rng.getrandbits(32),
            rng.getrandbits(32),
            rng.getrandbits(32),
            rng.getrandbits(32),
            rng.getrandbits(32),
            rng.getrandbits(32),
            rng.getrandbits(32),
            rng.getrandbits(32),
        ))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x4667F0)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    preset = machine.alloc(0x40)
    state = {"rx": 0, "ry": 0, "ret": 0, "room_arg": None, "critter": None}

    def h_room_coords(e):
        state["room_arg"] = e.arg(0)
        rect_ptr = e.arg(1)
        e.w32(rect_ptr, state["rx"])
        e.w32(rect_ptr + 4, state["ry"])
        return 0

    def h_critter_make(e):
        state["critter"] = (
            e.mu.reg_read(UC_X86_REG_ECX),
            e.mu.reg_read(UC_X86_REG_EDX),
            e.arg(0),
            e.arg(1),
            e.arg(2),
        )
        return state["ret"]

    machine.hook(ROOM_COORDS, h_room_coords, 2)
    machine.hook(CRITTER_MAKE, h_critter_make, 3)

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for room, rx, ry, f00, f04, f08, f14, f18, cret in cases:
        machine.w32(preset + 0x00, f00)
        machine.w32(preset + 0x04, f04)
        machine.w32(preset + 0x08, f08)
        machine.w32(preset + 0x14, f14)
        machine.w32(preset + 0x18, f18)
        state["rx"] = rx
        state["ry"] = ry
        state["ret"] = cret
        state["room_arg"] = None
        state["critter"] = None
        eax = machine.call(FUNC, ecx=room, regs={"esi": preset}, limit=CALL_LIMIT)
        actuals.append((eax & 0xFFFFFFFF, (state["room_arg"], state["critter"])))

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
