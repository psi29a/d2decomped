#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_0050de10: fixed-point perspective projection of a world point.

    cd tools/emu && .venv/bin/python ddraw_perspective_project.py \
        --exe /path/to/game.exe --mutation-check

Disassembly (0x0050de10..0x0050defb, 236 bytes, fastcall RET 0x10, no calls):
- Inputs: ECX = world x, EDX = world y, [EBP+0x8] = unused,
  [EBP+0xc] = out_x ptr, [EBP+0x10] = out_y ptr, [EBP+0x14] = scale mode.
- Globals: DAT_00880b60 (cam_x), DAT_00880b68 (cam_y), DAT_00880b6c (pointer
  to 0x2000-entry int32 perspective LUT), DAT_007c9138 (screen width),
  DAT_007c913c (screen height), writes DAT_00880b64 (projected scale).

# gaps-runs: 0050de10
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
FUNC = 0x0050DE10
G_CAM_X = 0x00880B60
G_SCALE = 0x00880B64
G_CAM_Y = 0x00880B68
G_LUT = 0x00880B6C
G_W = 0x007C9138
G_H = 0x007C913C
LUT_LEN = 0x2000
CALL_LIMIT = 50000

CLAIMS = (
    "swap_cam_axes",
    "wrong_y_bias",
    "swap_mode_multipliers",
    "wrong_lut2_offset",
    "wrong_height_offset",
    "ret_cleanup_wrong",
)


class CaseFailure(Exception):
    pass


def s32(v):
    v &= 0xFFFFFFFF
    return v - 0x100000000 if v >= 0x80000000 else v


def trunc_div2(v):
    v = s32(v)
    return int(v / 2)


def simulate(case, lut, claim=None):
    x, y, cam_x, cam_y, w, h, mode = case
    cx, cy = (cam_y, cam_x) if claim == "swap_cam_axes" else (cam_x, cam_y)
    dx = s32(x - cx)
    dy = s32(y - cy)
    edx = s32(dx * 24) >> 16
    ecx = s32(dy * 24) >> 16
    eax = s32(s32(ecx + edx) * 0x2D4)
    edi = s32(eax * -0x200) >> 10
    ebx = s32(eax * 0x376) >> 20
    diff = s32(ecx - edx)
    idx1 = (ebx - 0x1000) & 0x1FFF
    lut1 = lut[idx1]
    ox = s32((s32(s32(diff * lut1) * 0x2D4) >> 20) + trunc_div2(w))
    esi = s32(lut1 * edi) >> 20
    y_bias = 0 if claim == "wrong_y_bias" else -16
    oy = s32(trunc_div2(h) + esi + y_bias)
    lut2_off = 0x1000 if claim == "wrong_lut2_offset" else 0xF80
    idx2 = (ebx - lut2_off) & 0x1FFF
    h_off = 0x37000 if claim == "wrong_height_offset" else 0x37400
    t = s32(s32(edi + h_off) * lut[idx2]) >> 20
    scale_base = s32(esi - t)
    if claim == "swap_mode_multipliers":
        mult = 0x466 if mode != 0 else 0x4CC
    else:
        mult = 0x4CC if mode != 0 else 0x466
    scale = s32(s32(scale_base * mult) >> 10)
    return ox & 0xFFFFFFFF, oy & 0xFFFFFFFF, scale & 0xFFFFFFFF


def fixed_cases():
    return [
        (0x100000, 0x080000, 0x040000, 0x020000, 800, 600, 0),
        (0x100000, 0x080000, 0x040000, 0x020000, 800, 600, 1),
        (-0x090000, 0x050000, 0x010000, -0x030000, 640, 480, 0),
        (0x020000, -0x070000, -0x020000, 0x040000, 801, 601, 1),
        (0, 0, 0, 0, 800, 600, 0),
    ]


def build_cases(count, seed):
    cases = list(fixed_cases())
    rng = random.Random(seed)
    for _ in range(max(0, count - len(cases))):
        x = rng.randint(-0x400000, 0x400000)
        y = rng.randint(-0x400000, 0x400000)
        cam_x = rng.randint(-0x400000, 0x400000)
        cam_y = rng.randint(-0x400000, 0x400000)
        w = rng.choice([640, 800, 801, -101, 1024])
        h = rng.choice([480, 600, 601, -77, 768])
        mode = rng.choice([0, 1, 2, -1])
        cases.append((x, y, cam_x, cam_y, w, h, mode))
    return cases


def verify(machine, addrs, case, lut, claim=None):
    lut_addr, ox_addr, oy_addr = addrs
    x, y, cam_x, cam_y, w, h, mode = case
    machine.w32(G_CAM_X, cam_x & 0xFFFFFFFF)
    machine.w32(G_CAM_Y, cam_y & 0xFFFFFFFF)
    machine.w32(G_LUT, lut_addr)
    machine.w32(G_W, w & 0xFFFFFFFF)
    machine.w32(G_H, h & 0xFFFFFFFF)
    machine.w32(G_SCALE, 0xDEADBEEF)
    machine.w32(ox_addr, 0xAAAAAAAA)
    machine.w32(oy_addr, 0xBBBBBBBB)

    want_ox, want_oy, want_scale = simulate(case, lut, claim)
    esp0 = emu.STACK + emu.STACK_SIZE - 0x1000
    machine.call(
        FUNC,
        0x12345678,
        ox_addr,
        oy_addr,
        mode & 0xFFFFFFFF,
        ecx=x & 0xFFFFFFFF,
        edx=y & 0xFFFFFFFF,
        limit=CALL_LIMIT,
    )

    diffs = []
    got_ox = machine.r32(ox_addr)
    got_oy = machine.r32(oy_addr)
    got_scale = machine.r32(G_SCALE)
    if got_ox != want_ox:
        diffs.append(f"out_x={got_ox:#x} want {want_ox:#x}")
    if got_oy != want_oy:
        diffs.append(f"out_y={got_oy:#x} want {want_oy:#x}")
    if got_scale != want_scale:
        diffs.append(f"scale={got_scale:#x} want {want_scale:#x}")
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


def run_suite(machine, addrs, cases, lut, claim=None):
    for case in cases:
        verify(machine, addrs, case, lut, claim)


def main():
    ap = argparse.ArgumentParser(description="Oracle for FUN_0050de10 (ddraw_perspective_project)")
    ap.add_argument("--exe", required=True, help="path to stock 1.14d Game.exe")
    ap.add_argument("--count", type=int, default=60, help="minimum total cases to run")
    ap.add_argument("--seed", type=int, default=20261222, help="PRNG seed")
    ap.add_argument("--mutation-check", action="store_true", help="verify planted model bugs fail")
    args = ap.parse_args()

    exe_path = Path(args.exe)
    digest = hashlib.sha256(exe_path.read_bytes()).hexdigest()
    if digest != GAME_SHA256:
        raise SystemExit(f"unexpected exe sha256: {digest}")

    machine = emu.Emu(str(exe_path))
    lut_addr = machine.alloc(LUT_LEN * 4)
    rng = random.Random(20261222)
    lut = [rng.randint(-0x20000, 0x20000) for _ in range(LUT_LEN)]
    machine.mu.mem_write(lut_addr, struct.pack(f"<{LUT_LEN}i", *lut))
    addrs = (lut_addr, machine.alloc(16), machine.alloc(16))

    cases = build_cases(args.count, args.seed)
    run_suite(machine, addrs, cases, lut)
    print(f"FUN_0050de10 (ddraw_perspective_project): {len(cases)} cases ok")

    if args.mutation_check:
        escaped = []
        for claim in CLAIMS:
            try:
                run_suite(machine, addrs, cases, lut, claim=claim)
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
