#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_00512930: DirectDraw 8-bit clipped line drawer.

    cd tools/emu && .venv/bin/python ddraw_draw_line.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 00512930
"""

import argparse
import hashlib
import random
import struct
from pathlib import Path

from unicorn.x86_const import (
    UC_X86_REG_EBP,
    UC_X86_REG_EBX,
    UC_X86_REG_EDI,
    UC_X86_REG_EIP,
    UC_X86_REG_ESI,
    UC_X86_REG_ESP,
)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x00512930
SCREEN_W = 0x007C9138
SCREEN_H = 0x007C913C
FB_PTR = 0x007C9154
CALL_LIMIT = 100000

CLAIMS = (
    "skip_start_pixel",
    "wrong_clip_max",
    "wrong_err_cmp",
    "swap_step_sign",
    "wrong_stride",
    "skip_y_major",
)


class CaseFailure(Exception):
    pass


def simulate(case, claim=None):
    w, h, x0, y0, x1, y1, color = case
    buf = bytearray(w * h)

    def plot(px, py):
        max_w = w - 1 if claim == "wrong_clip_max" else w
        if 0 <= px < max_w and 0 <= py < h:
            stride = w + 1 if claim == "wrong_stride" else w
            idx = py * stride + px
            if 0 <= idx < len(buf):
                buf[idx] = color & 0xFF

    dx = x1 - x0
    dy = y1 - y0
    sx = -1 if dx < 0 else 1
    sy = -1 if dy < 0 else 1
    if claim == "swap_step_sign":
        sx = -sx
    adx = abs(dx)
    ady = abs(dy)

    x, y = x0, y0
    if claim != "skip_start_pixel":
        plot(x, y)

    err = 0
    if adx < ady:
        if claim != "skip_y_major":
            for _ in range(ady):
                y += sy
                err += adx
                cond = (err >= ady) if claim == "wrong_err_cmp" else (err > ady)
                if cond:
                    x += sx
                    err -= ady
                plot(x, y)
    else:
        for _ in range(adx):
            x += sx
            err += ady
            cond = (err >= adx) if claim == "wrong_err_cmp" else (err > adx)
            if cond:
                y += sy
                err -= adx
            plot(x, y)
    return bytes(buf)


def fixed_cases():
    # (w, h, x0, y0, x1, y1, color)
    return [
        (32, 24, 1, 2, 20, 9, 0xA5),
        (32, 24, 15, 22, 10, 2, 0x5A),
        (32, 24, 5, 5, 5, 5, 0x77),
        (32, 24, -4, 3, 35, 12, 0x33),
        (32, 24, 31, 0, 31, 23, 0xCC),
        (20, 16, 18, 14, 2, 10, 0x91),
    ]


def build_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    while len(cases) < count:
        w = rng.randint(8, 40)
        h = rng.randint(8, 32)
        cases.append((
            w,
            h,
            rng.randint(-6, w + 5),
            rng.randint(-6, h + 5),
            rng.randint(-6, w + 5),
            rng.randint(-6, h + 5),
            rng.randint(1, 255),
        ))
    return cases


def verify(machine, fb_ptr, case, claim=None):
    w, h, x0, y0, x1, y1, color = case
    mu = machine.mu
    mu.mem_write(SCREEN_W, struct.pack("<i", w))
    mu.mem_write(SCREEN_H, struct.pack("<i", h))
    mu.mem_write(FB_PTR, struct.pack("<I", fb_ptr))
    mu.mem_write(fb_ptr, bytes(w * h))

    saved = {r: mu.reg_read(r) for r in (UC_X86_REG_EBX, UC_X86_REG_ESI, UC_X86_REG_EDI, UC_X86_REG_EBP)}
    esp0 = emu.STACK + emu.STACK_SIZE - 0x1000

    machine.call(
        FUNC,
        x1 & 0xFFFFFFFF, y1 & 0xFFFFFFFF, color & 0xFF, 0,
        ecx=x0 & 0xFFFFFFFF,
        edx=y0 & 0xFFFFFFFF,
        limit=CALL_LIMIT,
    )

    got = bytes(mu.mem_read(fb_ptr, w * h))
    want = simulate(case, claim)
    diffs = []
    if got != want:
        diffs.append("framebuffer mismatch")
    for r, v in saved.items():
        if mu.reg_read(r) != v:
            diffs.append(f"clobbered reg {r}")
    if mu.reg_read(UC_X86_REG_ESP) != esp0:
        diffs.append(f"ESP={mu.reg_read(UC_X86_REG_ESP):#x} want {esp0:#x}")
    if mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        diffs.append(f"EIP={mu.reg_read(UC_X86_REG_EIP):#x}")
    if diffs:
        raise CaseFailure("; ".join(diffs))


def run_suite(machine, fb_ptr, cases, claim=None):
    for case in cases:
        verify(machine, fb_ptr, case, claim)


def main():
    ap = argparse.ArgumentParser(description="Oracle for FUN_00512930 (ddraw_draw_line)")
    ap.add_argument("--exe", required=True, help="path to stock 1.14d Game.exe")
    ap.add_argument("--count", type=int, default=40, help="minimum total cases to run")
    ap.add_argument("--seed", type=int, default=20261222, help="PRNG seed")
    ap.add_argument("--mutation-check", action="store_true", help="verify planted model bugs fail")
    args = ap.parse_args()

    digest = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    if digest != GAME_SHA256:
        raise SystemExit(f"unexpected exe sha256: {digest}")

    machine = emu.Emu(args.exe)
    fb_ptr = machine.alloc(0x1000)

    cases = build_cases(args.count, args.seed)
    run_suite(machine, fb_ptr, cases)
    print(f"FUN_00512930 (ddraw_draw_line): {len(cases)} cases ok")

    if args.mutation_check:
        escaped = []
        for claim in CLAIMS:
            try:
                run_suite(machine, fb_ptr, cases, claim=claim)
            except CaseFailure:
                print(f"  mutation {claim}: caught")
            else:
                print(f"  mutation {claim}: ESCAPED")
                escaped.append(claim)
        if escaped:
            raise SystemExit(f"escaped mutations: {', '.join(escaped)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
