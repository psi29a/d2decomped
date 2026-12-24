#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_006c7ef0: convert the 8-bit indexed GDI framebuffer to 24-bit RGB.

    cd tools/emu && .venv/bin/python gdi_frame_to_rgb24.py \
        --exe /path/to/game.exe --mutation-check

Disassembly (0x006c7ef0..0x006c7f81, 146 bytes, plain RET, no calls):
- Input: ECX = destination 24-bit RGB buffer.
- Globals: DAT_007c9154 (source 8-bit framebuffer), DAT_007c9138 (signed
  width), DAT_007c913c (signed height), 0x00989c40 (256-entry 4-byte BGRA
  palette table).
- If height <= 0 or width <= 0, writes nothing.
- For each pixel index idx, writes three bytes: pal[idx*4 + 2], pal[idx*4 + 1],
  pal[idx*4 + 0] (RGB order), advancing destination by 3*width per row and
  source by width per row.
- Always returns EAX = 1.

# gaps-runs: 006c7ef0
"""

import argparse
import hashlib
import random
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
FUNC = 0x006C7EF0
G_FB = 0x007C9154
G_W = 0x007C9138
G_H = 0x007C913C
G_PAL = 0x00989C40
SRC_MAX = 1024
DST_MAX = 3072
CALL_LIMIT = 500000

CLAIMS = (
    "bgr_order_instead_of_rgb",
    "swap_g_and_b",
    "wrong_row_dst_stride",
    "return_zero",
    "write_on_nonpositive_height",
    "write_on_nonpositive_width",
)


class CaseFailure(Exception):
    pass


def simulate(width, height, src_bytes, pal, bg_dst, claim=None):
    dst = bytearray(bg_dst)
    if height <= 0:
        if claim == "write_on_nonpositive_height":
            dst[0] ^= 0xFF
        return bytes(dst), (0 if claim == "return_zero" else 1)
    if width <= 0:
        if claim == "write_on_nonpositive_width":
            dst[0] ^= 0xFF
        return bytes(dst), (0 if claim == "return_zero" else 1)
    dst_row = 0
    src_row = 0
    for _ in range(height):
        for c in range(width):
            idx = src_bytes[src_row + c]
            b0 = pal[idx * 4 + 0]
            b1 = pal[idx * 4 + 1]
            b2 = pal[idx * 4 + 2]
            if claim == "bgr_order_instead_of_rgb":
                rgb = (b0, b1, b2)
            elif claim == "swap_g_and_b":
                rgb = (b2, b0, b1)
            else:
                rgb = (b2, b1, b0)
            off = dst_row + c * 3
            dst[off] = rgb[0]
            dst[off + 1] = rgb[1]
            dst[off + 2] = rgb[2]
        dst_row += (width * 2) if claim == "wrong_row_dst_stride" else (width * 3)
        src_row += width
    return bytes(dst), (0 if claim == "return_zero" else 1)


def fixed_cases():
    return [
        (4, 0, bytes(range(16))),
        (4, -2, bytes(range(16))),
        (0, 3, bytes(range(16))),
        (-3, 3, bytes(range(16))),
        (5, 3, bytes(((i * 17 + 9) & 0xFF) for i in range(15))),
        (1, 1, bytes([0x7F])),
    ]


def build_cases(count, seed):
    cases = list(fixed_cases())
    rng = random.Random(seed)
    for _ in range(max(0, count - len(cases))):
        w = rng.choice([-2, 0, rng.randint(1, 32)])
        h = rng.choice([-1, 0, rng.randint(1, 24)])
        sz = max(1, max(0, w) * max(0, h))
        src = bytes(rng.randrange(0, 256) for _ in range(sz))
        cases.append((w, h, src))
    return cases


def verify(machine, addrs, case, pal, claim=None):
    src_addr, dst_addr = addrs
    width, height, src_bytes = case
    bg_dst = bytes(((i * 31 + 0x22) & 0xFF) for i in range(DST_MAX))
    machine.mu.mem_write(src_addr, src_bytes)
    machine.mu.mem_write(dst_addr, bg_dst)
    machine.mu.mem_write(G_PAL, pal)
    machine.w32(G_FB, src_addr)
    machine.w32(G_W, width & 0xFFFFFFFF)
    machine.w32(G_H, height & 0xFFFFFFFF)

    want_dst, want_eax = simulate(width, height, src_bytes, pal, bg_dst, claim)
    esp0 = emu.STACK + emu.STACK_SIZE - 0x1000
    got_eax = machine.call(FUNC, ecx=dst_addr, limit=CALL_LIMIT)

    diffs = []
    got_dst = bytes(machine.mu.mem_read(dst_addr, DST_MAX))
    if got_dst != want_dst:
        diffs.append("RGB24 buffer mismatch")
    if got_eax != want_eax:
        diffs.append(f"EAX={got_eax:#x} want {want_eax:#x}")
    mu = machine.mu
    for reg_name, reg_id in (
        ("EBX", UC_X86_REG_EBX),
        ("EBP", UC_X86_REG_EBP),
        ("ESI", UC_X86_REG_ESI),
        ("EDI", UC_X86_REG_EDI),
    ):
        val = mu.reg_read(reg_id)
        if val:
            diffs.append(f"{reg_name}={val:#x} want 0")
    if mu.reg_read(UC_X86_REG_ESP) != esp0:
        diffs.append(f"ESP={mu.reg_read(UC_X86_REG_ESP):#x} want {esp0:#x}")
    if mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        diffs.append(f"EIP={mu.reg_read(UC_X86_REG_EIP):#x}")
    if diffs:
        raise CaseFailure("; ".join(diffs))


def run_suite(machine, addrs, cases, pal, claim=None):
    for case in cases:
        verify(machine, addrs, case, pal, claim)


def main():
    ap = argparse.ArgumentParser(description="Oracle for FUN_006c7ef0 (gdi_frame_to_rgb24)")
    ap.add_argument("--exe", required=True, help="path to stock 1.14d Game.exe")
    ap.add_argument("--count", type=int, default=40, help="minimum total cases to run")
    ap.add_argument("--seed", type=int, default=20261222, help="PRNG seed")
    ap.add_argument("--mutation-check", action="store_true", help="verify planted model bugs fail")
    args = ap.parse_args()

    exe_path = Path(args.exe)
    digest = hashlib.sha256(exe_path.read_bytes()).hexdigest()
    if digest != GAME_SHA256:
        raise SystemExit(f"unexpected exe sha256: {digest}")

    machine = emu.Emu(str(exe_path))
    addrs = (machine.alloc(SRC_MAX), machine.alloc(DST_MAX))
    pal = bytes(((idx * 73 + c * 19 + 0x11) & 0xFF) for idx in range(256) for c in range(4))
    cases = build_cases(args.count, args.seed)
    run_suite(machine, addrs, cases, pal)
    print(f"FUN_006c7ef0 (gdi_frame_to_rgb24): {len(cases)} cases ok")

    if args.mutation_check:
        escaped = []
        for claim in CLAIMS:
            try:
                run_suite(machine, addrs, cases, pal, claim=claim)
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
