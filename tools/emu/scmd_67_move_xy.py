#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_0045cde0: unpack S->C 0x67 move-to-(x, y) packet and dispatch FUN_00480c10.

    cd tools/emu && .venv/bin/python scmd_67_move_xy.py \
        --exe /path/to/game.exe --mutation-check

Disassembly (0x0045cde0..0x0045ce2d, 78 bytes, fastcall RET, 1 callee):
- Inputs: ECX = unit pointer, EDX = 16-byte packet pointer.
- Builds a 7-dword stack array from packet bytes:
    [0] = u16 [pkt+0x6], [1] = u16 [pkt+0x8], [2] = u8 [pkt+0xa],
    [3] = u8 [pkt+0xc],  [4] = s16 [pkt+0xd] (sign-extended),
    [5] = u8 [pkt+0xf],  [6] = u8 [pkt+0xb].
- Calls FUN_00480c10(ECX=u8 [pkt+5], EDX=unit, &array, 1) (fastcall RET 8)
  and returns its EAX.

# gaps-runs: 0045cde0
"""

import argparse
import hashlib
import random
import struct
from pathlib import Path

from unicorn.x86_const import (
    UC_X86_REG_EBP,
    UC_X86_REG_EBX,
    UC_X86_REG_ECX,
    UC_X86_REG_EDI,
    UC_X86_REG_EDX,
    UC_X86_REG_EIP,
    UC_X86_REG_ESI,
    UC_X86_REG_ESP,
)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x0045CDE0
CALLEE = 0x00480C10
CALL_LIMIT = 50000

CLAIMS = (
    "zext_field4_instead_of_sext",
    "swap_fields_3_and_6",
    "wrong_ecx_offset",
    "wrong_flag_arg",
    "swap_x_and_y",
    "wrong_return_value",
)


class CaseFailure(Exception):
    pass


def simulate(unit, pkt, ret_val, claim=None):
    x, y = struct.unpack_from("<HH", pkt, 6)
    if claim == "swap_x_and_y":
        x, y = y, x
    b_a = pkt[0xA]
    b_b = pkt[0xB]
    b_c = pkt[0xC]
    s_d = struct.unpack_from("<H" if claim == "zext_field4_instead_of_sext" else "<h", pkt, 0xD)[0] & 0xFFFFFFFF
    b_f = pkt[0xF]
    if claim == "swap_fields_3_and_6":
        arr = [x, y, b_a, b_b, s_d, b_f, b_c]
    else:
        arr = [x, y, b_a, b_c, s_d, b_f, b_b]
    ecx_val = pkt[4] if claim == "wrong_ecx_offset" else pkt[5]
    flag = 0 if claim == "wrong_flag_arg" else 1
    out_ret = (ret_val ^ 1) if claim == "wrong_return_value" else ret_val
    return ecx_val, unit, arr, flag, out_ret


def fixed_cases():
    return [
        (0x20010000, bytes([0x67, 1, 2, 3, 4, 0x12, 0x34, 0x12, 0x78, 0x56, 0xAA, 0xBB, 0xCC, 0xFE, 0xFF, 0xDD]), 0x1001),
        (0x20020040, bytes([0x67, 0, 0, 0, 9, 0xFF, 0x00, 0x80, 0xFF, 0x7F, 0x01, 0x02, 0x03, 0x00, 0x80, 0x04]), 0),
        (0x20030080, bytes([0x67, 5, 6, 7, 8, 0x00, 0x10, 0x00, 0x20, 0x00, 0x7F, 0x80, 0x81, 0x34, 0x12, 0xFF]), 0xDEADBEEF),
    ]


def build_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    while len(cases) < count:
        unit = rng.randrange(0x1000, 0x7FFF0000)
        pkt = bytes(rng.randrange(0, 256) for _ in range(16))
        ret_val = rng.randrange(0, 0x100000000)
        cases.append((unit, pkt, ret_val))
    return cases


def verify(machine, state, pkt_ptr, case, claim=None):
    unit, pkt, ret_val = case
    mu = machine.mu
    mu.mem_write(pkt_ptr, pkt)
    state["calls"].clear()
    state["ret"] = ret_val
    saved = {r: mu.reg_read(r) for r in (UC_X86_REG_EBX, UC_X86_REG_ESI, UC_X86_REG_EDI, UC_X86_REG_EBP)}
    esp0 = emu.STACK + emu.STACK_SIZE - 0x1000

    eax = machine.call(FUNC, ecx=unit, edx=pkt_ptr, limit=CALL_LIMIT)

    want_ecx, want_edx, want_arr, want_flag, want_ret = simulate(unit, pkt, ret_val, claim)
    diffs = []
    if len(state["calls"]) != 1:
        diffs.append(f"calls={len(state['calls'])} want 1")
    else:
        got_ecx, got_edx, got_arr, got_flag = state["calls"][0]
        if (got_ecx, got_edx, got_arr, got_flag) != (want_ecx, want_edx, want_arr, want_flag):
            diffs.append(f"call=({got_ecx:#x},{got_edx:#x},{got_arr},{got_flag}) want ({want_ecx:#x},{want_edx:#x},{want_arr},{want_flag})")
    if eax != want_ret:
        diffs.append(f"eax={eax:#x} want {want_ret:#x}")
    for r, v in saved.items():
        if mu.reg_read(r) != v:
            diffs.append(f"clobbered reg {r}")
    if mu.reg_read(UC_X86_REG_ESP) != esp0:
        diffs.append(f"ESP={mu.reg_read(UC_X86_REG_ESP):#x} want {esp0:#x}")
    if mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        diffs.append(f"EIP={mu.reg_read(UC_X86_REG_EIP):#x}")
    if diffs:
        raise CaseFailure("; ".join(diffs))


def run_suite(machine, state, pkt_ptr, cases, claim=None):
    for case in cases:
        verify(machine, state, pkt_ptr, case, claim)


def main():
    ap = argparse.ArgumentParser(description="Oracle for FUN_0045cde0 (scmd_67_move_xy)")
    ap.add_argument("--exe", required=True, help="path to stock 1.14d Game.exe")
    ap.add_argument("--count", type=int, default=50, help="minimum total cases to run")
    ap.add_argument("--seed", type=int, default=20261222, help="PRNG seed")
    ap.add_argument("--mutation-check", action="store_true", help="verify planted model bugs fail")
    args = ap.parse_args()

    digest = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    if digest != GAME_SHA256:
        raise SystemExit(f"unexpected exe sha256: {digest}")

    machine = emu.Emu(args.exe)
    state = {"calls": [], "ret": 0}

    def on_callee(e):
        arr_ptr = e.arg(0)
        arr = [e.r32(arr_ptr + 4 * i) for i in range(7)]
        state["calls"].append((e.mu.reg_read(UC_X86_REG_ECX), e.mu.reg_read(UC_X86_REG_EDX), arr, e.arg(1)))
        return state["ret"]

    machine.hook(CALLEE, on_callee, 2)
    pkt_ptr = machine.alloc(0x20)
    cases = build_cases(args.count, args.seed)
    run_suite(machine, state, pkt_ptr, cases)
    print(f"FUN_0045cde0 (scmd_67_move_xy): {len(cases)} cases ok")

    if args.mutation_check:
        escaped = []
        for claim in CLAIMS:
            try:
                run_suite(machine, state, pkt_ptr, cases, claim=claim)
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
