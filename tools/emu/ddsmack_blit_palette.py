#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_00513380: DirectDraw Smacker palette-mapped 2D blit into the framebuffer.

    cd tools/emu && .venv/bin/python ddsmack_blit_palette.py \
        --exe /path/to/game.exe --mutation-check

Disassembly (0x00513380..0x005133f0, 113 bytes, RET 0x4, no calls):
- Inputs: EAX = rect pointer (+0x8 = x, +0xc = bottom), ECX = row count,
  [EBP+0x8] = width in pixels.
- Globals: DAT_008816b0 (source pixel buffer), DAT_008815b0 (256-byte palette
  lookup table), DAT_007c9154 (framebuffer base), DAT_007c9138 (stride).
- Returns without writing if DAT_008816b0 is null or row count is zero.
- Destination starts at (bottom - rows) * stride + x + framebuffer_base.
- Each row maps width source bytes through DAT_008815b0 into destination, then
  advances destination by stride and source by width.

# gaps-runs: 00513380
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
FUNC = 0x00513380
G_SRC = 0x008816B0
G_PAL = 0x008815B0
G_FB = 0x007C9154
G_STRIDE = 0x007C9138
FB_MAX = 4096
SRC_MAX = 2048
CALL_LIMIT = 500000

CLAIMS = (
    "skip_null_src_guard",
    "bypass_palette_lut",
    "wrong_start_row",
    "wrong_x_offset",
    "wrong_dst_stride",
    "wrong_src_advance",
    "ret_cleanup_wrong",
)


class CaseFailure(Exception):
    pass


def simulate(case, pal, bg_fb, claim=None):
    has_src, x, bottom, rows, width, stride, src_bytes = case
    fb = bytearray(bg_fb)
    if not has_src:
        if claim == "skip_null_src_guard" and rows > 0 and width > 0:
            fb[0] ^= 0xFF
        return bytes(fb)
    if rows == 0:
        return bytes(fb)
    start_row = bottom if claim == "wrong_start_row" else (bottom - rows)
    x_off = (x + 1) if claim == "wrong_x_offset" else x
    dst_off = start_row * stride + x_off
    src_off = 0
    for _ in range(rows):
        for c in range(width):
            raw = src_bytes[(src_off + c) % len(src_bytes)]
            fb[dst_off + c] = raw if claim == "bypass_palette_lut" else pal[raw]
        dst_off += (stride + 1) if claim == "wrong_dst_stride" else stride
        src_off += (width + 1) if claim == "wrong_src_advance" else width
    return bytes(fb)


def fixed_cases():
    return [
        (False, 2, 6, 4, 5, 16, bytes(range(20))),
        (True, 2, 6, 0, 5, 16, bytes(range(20))),
        (True, 2, 6, 4, 0, 16, bytes(range(20))),
        (True, 3, 7, 4, 5, 16, bytes(((i * 7 + 3) & 0xFF) for i in range(20))),
        (True, 0, 3, 3, 8, 12, bytes(((i * 13 + 1) & 0xFF) for i in range(24))),
    ]


def build_cases(count, seed):
    cases = list(fixed_cases())
    rng = random.Random(seed)
    for _ in range(max(0, count - len(cases))):
        has_src = rng.random() > 0.15
        stride = rng.randint(8, 64)
        width = rng.randint(0, stride - 4)
        x = rng.randint(0, stride - width)
        rows = rng.randint(0, 16)
        bottom = rows + rng.randint(0, 8)
        if bottom * stride > FB_MAX - 64:
            bottom = max(rows, (FB_MAX - 64) // stride)
        src_bytes = bytes(rng.randrange(0, 256) for _ in range(max(1, rows * width + 16)))
        cases.append((has_src, x, bottom, rows, width, stride, src_bytes))
    return cases


def verify(machine, addrs, case, pal, claim=None):
    rect_addr, fb_addr, src_addr = addrs
    has_src, x, bottom, rows, width, stride, src_bytes = case
    bg_fb = bytes(((i * 29 + 0x41) & 0xFF) for i in range(FB_MAX))
    machine.mu.mem_write(fb_addr, bg_fb)
    machine.mu.mem_write(src_addr, src_bytes)
    machine.mu.mem_write(G_PAL, pal)
    machine.w32(G_SRC, src_addr if has_src else 0)
    machine.w32(G_FB, fb_addr)
    machine.w32(G_STRIDE, stride)
    machine.mu.mem_write(rect_addr, b"\x00" * 16)
    machine.w32(rect_addr + 0x08, x)
    machine.w32(rect_addr + 0x0C, bottom)

    want_fb = simulate(case, pal, bg_fb, claim)
    esp0 = emu.STACK + emu.STACK_SIZE - 0x1000
    machine.call(
        FUNC,
        width,
        ecx=rows,
        limit=CALL_LIMIT,
        regs={"eax": rect_addr},
    )

    diffs = []
    got_fb = bytes(machine.mu.mem_read(fb_addr, FB_MAX))
    if got_fb != want_fb:
        diffs.append("framebuffer mismatch")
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
    want_esp = esp0 + (4 if claim == "ret_cleanup_wrong" else 0)
    if mu.reg_read(UC_X86_REG_ESP) != want_esp:
        diffs.append(f"ESP={mu.reg_read(UC_X86_REG_ESP):#x} want {want_esp:#x}")
    if mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        diffs.append(f"EIP={mu.reg_read(UC_X86_REG_EIP):#x}")
    if diffs:
        raise CaseFailure("; ".join(diffs))


def run_suite(machine, addrs, cases, pal, claim=None):
    for case in cases:
        verify(machine, addrs, case, pal, claim)


def main():
    ap = argparse.ArgumentParser(description="Oracle for FUN_00513380 (ddsmack_blit_palette)")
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
    addrs = (machine.alloc(32), machine.alloc(FB_MAX), machine.alloc(SRC_MAX))
    pal = bytes(((i * 197 + 53) & 0xFF) for i in range(256))
    cases = build_cases(args.count, args.seed)
    run_suite(machine, addrs, cases, pal)
    print(f"FUN_00513380 (ddsmack_blit_palette): {len(cases)} cases ok")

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
