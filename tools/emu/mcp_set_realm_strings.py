#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_00449d10: store the MCP 0x0E flag and two NUL-terminated strings.

    cd tools/emu && .venv/bin/python mcp_set_realm_strings.py \
        --exe /path/to/game.exe --mutation-check

Disassembly (0x00449d10..0x00449d4d, 62 bytes, stdcall RET 0xc, no calls):
- [EBP+0x8]: dword flag -> stored to DAT_00798f58, also left in EAX on return.
- [EBP+0xc]: pointer to first NUL-terminated string -> copied to 0x00799294.
- [EBP+0x10]: pointer to second NUL-terminated string -> copied to 0x00798f60.
- Copies include the terminating NUL byte; bytes beyond the NUL are untouched.

# gaps-runs: 00449d10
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
FUNC = 0x00449D10
DST_FLAG = 0x00798F58
DST_STR1 = 0x00799294
DST_STR2 = 0x00798F60
BUF_SPAN = 64
CALL_LIMIT = 50000

CLAIMS = (
    "swap_strings",
    "drop_flag_write",
    "drop_nul_str1",
    "drop_nul_str2",
    "wrong_eax_return",
    "ret_cleanup_wrong",
)


class CaseFailure(Exception):
    pass


def simulate(flag, s1, s2, bg1, bg2, claim=None):
    b1 = bytearray(bg1)
    b2 = bytearray(bg2)
    src1, src2 = (s2, s1) if claim == "swap_strings" else (s1, s2)
    c1 = src1 if claim == "drop_nul_str1" else (src1 + b"\x00")
    c2 = src2 if claim == "drop_nul_str2" else (src2 + b"\x00")
    b1[: len(c1)] = c1
    b2[: len(c2)] = c2
    want_flag = 0xDEADBEEF if claim == "drop_flag_write" else (flag & 0xFFFFFFFF)
    want_eax = ((flag ^ 1) & 0xFFFFFFFF) if claim == "wrong_eax_return" else (flag & 0xFFFFFFFF)
    return want_flag, bytes(b1), bytes(b2), want_eax


def fixed_cases():
    return [
        (1, b"USWest", b"RealmMsg"),
        (0, b"", b""),
        (0xFFFFFFFF, b"A", b"BCDEFGHIJ"),
        (0x12345678, b"alpha_1234", b""),
        (7, b"", b"beta_5678"),
    ]


def build_cases(count, seed):
    cases = list(fixed_cases())
    rng = random.Random(seed)
    alphabet = b"abcdefghijklmnopqrstuvwxyz0123456789_-."
    for _ in range(max(0, count - len(cases))):
        flag = rng.randrange(0, 1 << 32)
        n1 = rng.randint(0, 32)
        n2 = rng.randint(0, 32)
        s1 = bytes(rng.choice(alphabet) for _ in range(n1))
        s2 = bytes(rng.choice(alphabet) for _ in range(n2))
        cases.append((flag, s1, s2))
    return cases


def verify(machine, src1_addr, src2_addr, flag, s1, s2, claim=None):
    bg1 = bytes(((i * 19 + 0x55) & 0xFF) or 1 for i in range(BUF_SPAN))
    bg2 = bytes(((i * 23 + 0xAA) & 0xFF) or 1 for i in range(BUF_SPAN))
    machine.w32(DST_FLAG, 0xDEADBEEF)
    machine.mu.mem_write(DST_STR1, bg1)
    machine.mu.mem_write(DST_STR2, bg2)
    machine.mu.mem_write(src1_addr, s1 + b"\x00")
    machine.mu.mem_write(src2_addr, s2 + b"\x00")

    want_flag, want_b1, want_b2, want_eax = simulate(flag, s1, s2, bg1, bg2, claim)
    esp0 = emu.STACK + emu.STACK_SIZE - 0x1000
    got_eax = machine.call(FUNC, flag, src1_addr, src2_addr, limit=CALL_LIMIT)

    diffs = []
    got_flag = machine.r32(DST_FLAG)
    got_b1 = bytes(machine.mu.mem_read(DST_STR1, BUF_SPAN))
    got_b2 = bytes(machine.mu.mem_read(DST_STR2, BUF_SPAN))
    if got_flag != want_flag:
        diffs.append(f"flag={got_flag:#x} want {want_flag:#x}")
    if got_b1 != want_b1:
        diffs.append("str1 mismatch")
    if got_b2 != want_b2:
        diffs.append("str2 mismatch")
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
    want_esp = esp0 + (4 if claim == "ret_cleanup_wrong" else 0)
    if mu.reg_read(UC_X86_REG_ESP) != want_esp:
        diffs.append(f"ESP={mu.reg_read(UC_X86_REG_ESP):#x} want {want_esp:#x}")
    if mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        diffs.append(f"EIP={mu.reg_read(UC_X86_REG_EIP):#x}")
    if diffs:
        raise CaseFailure("; ".join(diffs))


def run_suite(machine, src1_addr, src2_addr, cases, claim=None):
    for flag, s1, s2 in cases:
        verify(machine, src1_addr, src2_addr, flag, s1, s2, claim)


def main():
    ap = argparse.ArgumentParser(description="Oracle for FUN_00449d10 (mcp_set_realm_strings)")
    ap.add_argument("--exe", required=True, help="path to stock 1.14d Game.exe")
    ap.add_argument("--count", type=int, default=50, help="minimum total cases to run")
    ap.add_argument("--seed", type=int, default=20261222, help="PRNG seed")
    ap.add_argument("--mutation-check", action="store_true", help="verify planted model bugs fail")
    args = ap.parse_args()

    exe_path = Path(args.exe)
    digest = hashlib.sha256(exe_path.read_bytes()).hexdigest()
    if digest != GAME_SHA256:
        raise SystemExit(f"unexpected exe sha256: {digest}")

    machine = emu.Emu(str(exe_path))
    src1_addr = machine.alloc(BUF_SPAN)
    src2_addr = machine.alloc(BUF_SPAN)
    cases = build_cases(args.count, args.seed)
    run_suite(machine, src1_addr, src2_addr, cases)
    print(f"FUN_00449d10 (mcp_set_realm_strings): {len(cases)} cases ok")

    if args.mutation_check:
        escaped = []
        for claim in CLAIMS:
            try:
                run_suite(machine, src1_addr, src2_addr, cases, claim=claim)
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
