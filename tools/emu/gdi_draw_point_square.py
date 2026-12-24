#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_00512e80: GDI driver square dot around a point (vtable +0xb4).

    cd tools/emu && .venv/bin/python gdi_draw_point_square.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 00512e80
"""

import argparse
import hashlib
import random
import struct
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x00512E80
IAT_SET_RECT = 0x006CC498
FILL_RECT = 0x00512D90
CALL_LIMIT = 20000

CLAIMS = (
    "draw_when_size_zero",
    "no_radius_decrement",
    "wrong_right_bottom",
    "swap_x_y",
    "wrong_color_byte",
    "skip_fill_rect_call",
)


def u32(v):
    return v & 0xFFFFFFFF


def model(x, y, size_byte, color_byte, defect=None):
    sb = size_byte & 0xFF
    cb = color_byte & 0xFF
    if sb == 0 and defect != "draw_when_size_zero":
        return (None, None)
    r = sb if defect == "no_radius_decrement" else ((sb - 1) & 0xFF)
    px, py = (y, x) if defect == "swap_x_y" else (x, y)
    off = 0 if defect == "wrong_right_bottom" else 1
    rect = (u32(px - r), u32(py - r), u32(px + r + off), u32(py + r + off))
    if defect == "skip_fill_rect_call":
        return (rect, None)
    c_out = 0 if defect == "wrong_color_byte" else cb
    return (rect, (rect, c_out))


def fixed_cases():
    return [
        (100, 200, 0, 0x55),
        (100, 200, 1, 0x55),
        (100, 200, 5, 0xAA),
        (0, 0, 255, 0x01),
        (0xFFFFFFFF, 10, 3, 0x7F),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    for _ in range(count):
        x = rng.getrandbits(32)
        y = rng.getrandbits(32)
        sb = rng.choice([0, 1, 2, 255, rng.randint(0, 255)])
        cb = rng.randint(0, 255)
        cases.append((x, y, sb, cb))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x512E80)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    pt_buf = machine.alloc(0x10)
    state = {"set_rect": None, "fill_rect": None}

    def h_set_rect(e):
        rc_ptr = e.arg(0)
        left, top, right, bottom = e.arg(1), e.arg(2), e.arg(3), e.arg(4)
        e.mu.mem_write(rc_ptr, struct.pack("<IIII", left, top, right, bottom))
        state["set_rect"] = (left, top, right, bottom)
        return 1, 5

    def h_fill_rect(e):
        ecx = e.mu.reg_read(UC_X86_REG_ECX)
        dl = e.mu.reg_read(UC_X86_REG_EDX) & 0xFF
        rect = struct.unpack("<IIII", e.read(ecx, 16))
        state["fill_rect"] = (rect, dl)
        return 0

    machine.slots[machine.r32(IAT_SET_RECT)] = ("SetRect", h_set_rect)
    machine.hook(FILL_RECT, h_fill_rect, 0)

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for x, y, sb, cb in cases:
        machine.w32(pt_buf, x)
        machine.w32(pt_buf + 4, y)
        state["set_rect"] = None
        state["fill_rect"] = None
        machine.call(FUNC, cb, ecx=pt_buf, edx=sb, limit=CALL_LIMIT)
        actuals.append((state["set_rect"], state["fill_rect"]))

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
