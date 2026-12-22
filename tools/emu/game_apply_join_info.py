#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_0044d5f0: copy join-info strings and scalar globals into game state.

    cd tools/emu && .venv/bin/python game_apply_join_info.py \
        --exe /path/to/game.exe --mutation-check

Disassembly (0x0044d5f0..0x0044d64f, 96 bytes, fastcall RET, 1 callee):
- Input: ECX = join-info record pointer.
- Compares 2 bytes at [ECX+0x37] against "0\\0" (0x6d5d64); if not equal,
  calls SStrCopy FUN_004135d0(0x70ef20, ECX+0x37, 0x7fffffff).
- Unconditionally calls FUN_004135d0(0x7a05dc, ECX+0x1f, 0x7fffffff).
- Copies u32 [ECX+0x19] -> [0x7a0610], u16 [ECX+0x1d] -> [0x7a0520],
  u32 [ECX+0x229] -> [0x7a05c0], and returns u32 [ECX+0x229] in EAX.

# gaps-runs: 0044d5f0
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
FUNC = 0x0044D5F0
CALLEE = 0x004135D0
DST_OPT = 0x0070EF20
DST_NAME = 0x007A05DC
ADDR_G19 = 0x007A0610
ADDR_G1D = 0x007A0520
ADDR_G229 = 0x007A05C0
MAX_LEN = 0x7FFFFFFF
CALL_LIMIT = 50000

CLAIMS = (
    "always_copy_opt_str",
    "only_check_first_byte_zero",
    "wrong_name_offset",
    "wrong_u16_store",
    "wrong_g19_store",
    "wrong_return_value",
)


class CaseFailure(Exception):
    pass


def simulate(info_ptr, opt_bytes, g19, g1d, g229, claim=None):
    calls = []
    if claim == "always_copy_opt_str":
        do_opt = True
    elif claim == "only_check_first_byte_zero":
        do_opt = opt_bytes[:1] != b"0"
    else:
        do_opt = opt_bytes[:2] != b"0\x00"
    if do_opt:
        calls.append((DST_OPT, info_ptr + 0x37, MAX_LEN))
    name_off = 0x20 if claim == "wrong_name_offset" else 0x1F
    calls.append((DST_NAME, info_ptr + name_off, MAX_LEN))
    out_g19 = (g19 ^ 1) if claim == "wrong_g19_store" else g19
    out_g1d = (g1d & 0xFF) if claim == "wrong_u16_store" else g1d
    out_ret = (g229 ^ 1) if claim == "wrong_return_value" else g229
    return calls, out_g19, out_g1d, g229, out_ret


def fixed_cases():
    return [
        (b"0\x00", 0x11223344, 0xABCD, 0x55667788),
        (b"01", 0x01020304, 0x1234, 0x99AABBCC),
        (b"ab", 0xFFFFFFFF, 0x00FF, 0x00000000),
        (b"\x00\x00", 0x80000000, 0x8001, 0xDEADBEEF),
    ]


def build_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    while len(cases) < count:
        opt_bytes = rng.choice([b"0\x00", b"01", b"1\x00", bytes([rng.randrange(0, 256), rng.randrange(0, 256)])])
        g19 = rng.randrange(0, 0x100000000)
        g1d = rng.randrange(0, 0x10000)
        g229 = rng.randrange(0, 0x100000000)
        cases.append((opt_bytes, g19, g1d, g229))
    return cases


def verify(machine, calls, info_ptr, case, claim=None):
    opt_bytes, g19, g1d, g229 = case
    mu = machine.mu
    mu.mem_write(info_ptr + 0x37, opt_bytes)
    machine.w32(info_ptr + 0x19, g19)
    mu.mem_write(info_ptr + 0x1D, struct.pack("<H", g1d))
    machine.w32(info_ptr + 0x229, g229)
    machine.w32(ADDR_G19, 0xCAFEBABE)
    mu.mem_write(ADDR_G1D, b"\xEE\xEE")
    machine.w32(ADDR_G229, 0xCAFEBABE)
    calls.clear()

    saved = {r: mu.reg_read(r) for r in (UC_X86_REG_EBX, UC_X86_REG_ESI, UC_X86_REG_EDI, UC_X86_REG_EBP)}
    esp0 = emu.STACK + emu.STACK_SIZE - 0x1000

    eax = machine.call(FUNC, ecx=info_ptr, limit=CALL_LIMIT)

    want_calls, want_g19, want_g1d, want_g229, want_ret = simulate(info_ptr, opt_bytes, g19, g1d, g229, claim)
    diffs = []
    if calls != want_calls:
        diffs.append(f"calls={calls} want {want_calls}")
    if machine.r32(ADDR_G19) != want_g19:
        diffs.append(f"g19={machine.r32(ADDR_G19):#x} want {want_g19:#x}")
    if machine.r16(ADDR_G1D) != want_g1d:
        diffs.append(f"g1d={machine.r16(ADDR_G1D):#x} want {want_g1d:#x}")
    if machine.r32(ADDR_G229) != want_g229:
        diffs.append(f"g229={machine.r32(ADDR_G229):#x} want {want_g229:#x}")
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


def run_suite(machine, calls, info_ptr, cases, claim=None):
    for case in cases:
        verify(machine, calls, info_ptr, case, claim)


def main():
    ap = argparse.ArgumentParser(description="Oracle for FUN_0044d5f0 (game_apply_join_info)")
    ap.add_argument("--exe", required=True, help="path to stock 1.14d Game.exe")
    ap.add_argument("--count", type=int, default=40, help="minimum total cases to run")
    ap.add_argument("--seed", type=int, default=20261222, help="PRNG seed")
    ap.add_argument("--mutation-check", action="store_true", help="verify planted model bugs fail")
    args = ap.parse_args()

    digest = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    if digest != GAME_SHA256:
        raise SystemExit(f"unexpected exe sha256: {digest}")

    machine = emu.Emu(args.exe)
    calls = []

    def on_callee(e):
        calls.append((e.arg(0), e.arg(1), e.arg(2)))
        return 0

    machine.hook(CALLEE, on_callee, 3)
    info_ptr = machine.alloc(0x240)
    cases = build_cases(args.count, args.seed)
    run_suite(machine, calls, info_ptr, cases)
    print(f"FUN_0044d5f0 (game_apply_join_info): {len(cases)} cases ok")

    if args.mutation_check:
        escaped = []
        for claim in CLAIMS:
            try:
                run_suite(machine, calls, info_ptr, cases, claim=claim)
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
