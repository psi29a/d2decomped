#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_0050dd60: Glide perspective world-to-screen projection.

    cd tools/emu && .venv/bin/python glide_perspective_project.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 0050dd60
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
FUNC = 0x0050DD60
CAM_X = 0x00880B60
CAM_Y = 0x00880B68
TABLE_PTR_GLOBAL = 0x00880B6C
SCREEN_W = 0x007C9138
SCREEN_H = 0x007C913C
CALL_LIMIT = 50000

CLAIMS = (
    "skip_cam_offset",
    "wrong_z_mult",
    "wrong_table_mask",
    "wrong_x_sign",
    "wrong_y_offset",
    "wrong_half_div",
)


class CaseFailure(Exception):
    pass


def s32(v):
    v &= 0xFFFFFFFF
    return v - 0x100000000 if v & 0x80000000 else v


def trunc_div2(v):
    v = s32(v)
    return int(v / 2)


def simulate(case, table, claim=None):
    x, y, z, cam_x, cam_y, sw, sh = case
    dx = s32(x) if claim == "skip_cam_offset" else s32(x - cam_x)
    dy = s32(y) if claim == "skip_cam_offset" else s32(y - cam_y)
    a = s32(dx * 24) >> 16
    c = s32(dy * 24) >> 16
    z_mult = 0x4C0 if claim == "wrong_z_mult" else 0x4CC
    esi = s32(z * z_mult)
    edi = s32(s32(c + a) * 0x2D4)
    d = s32(s32(edi * 0x376) + s32(esi << 9))
    mask = 0x0FFF if claim == "wrong_table_mask" else 0x1FFF
    idx = ((d >> 20) - 0x1000) & mask
    scale = table[idx]
    diff_ca = s32(a - c) if claim == "wrong_x_sign" else s32(c - a)
    x_term = s32(s32(diff_ca * scale) * 0x2D4) >> 20
    half_w = (s32(sw) >> 1) if claim == "wrong_half_div" else trunc_div2(sw)
    out_x = s32(x_term + half_w)
    esi2 = s32(s32(esi * 0x376) - s32(edi << 9)) >> 10
    y_term = s32(esi2 * scale) >> 20
    half_h = (s32(sh) >> 1) if claim == "wrong_half_div" else trunc_div2(sh)
    y_bias = -0x10 if claim == "wrong_y_offset" else -0x20
    out_y = s32(y_term + half_h + y_bias)
    return out_x, out_y


def fixed_cases():
    # (x, y, z, cam_x, cam_y, sw, sh)
    return [
        (0x20000, 0x10000, 0, 0x10000, 0x10000, 800, 600),
        (0x50000, 0x90000, 120, 0x30000, 0x20000, 640, 480),
        (-0x40000, 0x30000, -80, 0x10000, -0x20000, 800, 600),
        (0x100000, -0x80000, 500, 0x40000, 0x10000, -101, -75),
        (0x0, 0x0, 2000, 0x0, 0x0, 800, 600),
        (0x300000, 0x200000, 1000, 0x10000, 0x10000, 1024, 768),
    ]


def build_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    while len(cases) < count:
        cases.append((
            rng.randint(-0x400000, 0x400000),
            rng.randint(-0x400000, 0x400000),
            rng.randint(-2000, 2000),
            rng.randint(-0x200000, 0x200000),
            rng.randint(-0x200000, 0x200000),
            rng.choice((640, 800, 1024, -101, 799)),
            rng.choice((480, 600, 768, -75, 599)),
        ))
    return cases


def verify(machine, table_ptr, table, out_x_ptr, out_y_ptr, case, claim=None):
    x, y, z, cam_x, cam_y, sw, sh = case
    mu = machine.mu
    mu.mem_write(CAM_X, struct.pack("<i", cam_x))
    mu.mem_write(CAM_Y, struct.pack("<i", cam_y))
    mu.mem_write(TABLE_PTR_GLOBAL, struct.pack("<I", table_ptr))
    mu.mem_write(SCREEN_W, struct.pack("<i", sw))
    mu.mem_write(SCREEN_H, struct.pack("<i", sh))
    mu.mem_write(out_x_ptr, b"\x00\x00\x00\x00")
    mu.mem_write(out_y_ptr, b"\x00\x00\x00\x00")

    saved = {r: mu.reg_read(r) for r in (UC_X86_REG_EBX, UC_X86_REG_ESI, UC_X86_REG_EDI, UC_X86_REG_EBP)}
    esp0 = emu.STACK + emu.STACK_SIZE - 0x1000

    machine.call(FUNC, z & 0xFFFFFFFF, out_x_ptr, out_y_ptr, ecx=x & 0xFFFFFFFF, edx=y & 0xFFFFFFFF, limit=CALL_LIMIT)

    got_x = struct.unpack("<i", mu.mem_read(out_x_ptr, 4))[0]
    got_y = struct.unpack("<i", mu.mem_read(out_y_ptr, 4))[0]
    want_x, want_y = simulate(case, table, claim)
    diffs = []
    if (got_x, got_y) != (want_x, want_y):
        diffs.append(f"got=({got_x}, {got_y}) want=({want_x}, {want_y})")
    for r, v in saved.items():
        if mu.reg_read(r) != v:
            diffs.append(f"clobbered reg {r}")
    if mu.reg_read(UC_X86_REG_ESP) != esp0:
        diffs.append(f"ESP={mu.reg_read(UC_X86_REG_ESP):#x} want {esp0:#x}")
    if mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        diffs.append(f"EIP={mu.reg_read(UC_X86_REG_EIP):#x}")
    if diffs:
        raise CaseFailure("; ".join(diffs))


def run_suite(machine, table_ptr, table, out_x_ptr, out_y_ptr, cases, claim=None):
    for case in cases:
        verify(machine, table_ptr, table, out_x_ptr, out_y_ptr, case, claim)


def main():
    ap = argparse.ArgumentParser(description="Oracle for FUN_0050dd60 (glide_perspective_project)")
    ap.add_argument("--exe", required=True, help="path to stock 1.14d Game.exe")
    ap.add_argument("--count", type=int, default=40, help="minimum total cases to run")
    ap.add_argument("--seed", type=int, default=20261222, help="PRNG seed")
    ap.add_argument("--mutation-check", action="store_true", help="verify planted model bugs fail")
    args = ap.parse_args()

    digest = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    if digest != GAME_SHA256:
        raise SystemExit(f"unexpected exe sha256: {digest}")

    machine = emu.Emu(args.exe)
    table_ptr = machine.alloc(0x2000 * 4)
    out_x_ptr = machine.alloc(0x10)
    out_y_ptr = machine.alloc(0x10)
    rng = random.Random(0x50DD60)
    table = [rng.randint(0x200, 0x4000) for _ in range(0x2000)]
    machine.mu.mem_write(table_ptr, struct.pack("<8192i", *table))

    cases = build_cases(args.count, args.seed)
    run_suite(machine, table_ptr, table, out_x_ptr, out_y_ptr, cases)
    print(f"FUN_0050dd60 (glide_perspective_project): {len(cases)} cases ok")

    if args.mutation_check:
        escaped = []
        for claim in CLAIMS:
            try:
                run_suite(machine, table_ptr, table, out_x_ptr, out_y_ptr, cases, claim=claim)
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
