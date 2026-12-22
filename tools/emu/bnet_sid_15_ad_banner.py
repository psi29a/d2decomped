#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_00521150: Battle.net SID 0x15 ad-banner handler.

    cd tools/emu && .venv/bin/python bnet_sid_15_ad_banner.py \
        --exe /path/to/game.exe --mutation-check

Disassembly (0x00521150..0x005211c7, 120 bytes, fastcall RET, 1 callee):
- Inputs: ECX = payload pointer, EDX = payload length.
- Reads ad_id = [ECX]. If length < 0x11 (unsigned) or ad_id == [0x88252c],
  returns 1 without updating [0x88252c] or calling FUN_0051f910.
- Otherwise stores [0x88252c] = ad_id, locates str1 = ECX+0x10 and
  str2 = str1 + strlen(str1) + 1. If both str1 and str2 are non-empty,
  calls FUN_0051f910(ECX=0x80000003, EDX=5, ad_id, [ECX+4], ECX+8, str1, str2)
  (fastcall RET 0x14). Always returns 1.

# gaps-runs: 00521150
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
FUNC = 0x00521150
CALLEE = 0x0051F910
ADDR_LAST_ID = 0x0088252C
CALL_LIMIT = 50000

CLAIMS = (
    "wrong_min_length",
    "skip_duplicate_id_check",
    "skip_store_last_id",
    "call_when_str1_empty",
    "call_when_str2_empty",
    "wrong_str2_offset",
    "wrong_event_code",
)


class CaseFailure(Exception):
    pass


def simulate(buf_ptr, prev_id, ad_id, ext, str1, str2, length, claim=None):
    min_len = 0x10 if claim == "wrong_min_length" else 0x11
    if length < min_len:
        return 1, prev_id, []
    if claim != "skip_duplicate_id_check" and ad_id == prev_id:
        return 1, prev_id, []
    new_id = prev_id if claim == "skip_store_last_id" else ad_id
    s1_ptr = buf_ptr + 0x10
    s2_ptr = s1_ptr + len(str1) + (2 if claim == "wrong_str2_offset" else 1)
    ok1 = True if claim == "call_when_str1_empty" else len(str1) > 0
    ok2 = True if claim == "call_when_str2_empty" else len(str2) > 0
    if ok1 and ok2:
        code = 0x80000004 if claim == "wrong_event_code" else 0x80000003
        return 1, new_id, [(code, 5, ad_id, ext, buf_ptr + 8, s1_ptr, s2_ptr)]
    return 1, new_id, []


def fixed_cases():
    return [
        (100, 101, 0x31323334, b"banner.pcx", b"ad-target-one", 0x30),
        (100, 101, 0x11223344, b"a", b"b", 0x10),
        (100, 101, 0x11223344, b"a", b"b", 0x11),
        (100, 100, 0x11223344, b"banner.pcx", b"ad-target-x", 0x30),
        (100, 102, 0x11223344, b"", b"ad-target-x", 0x30),
        (100, 103, 0x11223344, b"banner.pcx", b"", 0x30),
    ]


def build_cases(count, seed):
    rng = random.Random(seed)
    strs = [b"", b"a", b"ad.pcx", b"ad-target-two"]
    cases = list(fixed_cases())
    while len(cases) < count:
        prev_id = rng.randrange(0, 10)
        ad_id = rng.randrange(0, 10)
        ext = rng.randrange(0, 0x100000000)
        s1 = rng.choice(strs)
        s2 = rng.choice(strs)
        length = rng.choice([0, 0x10, 0x11, 0x20, 0x40])
        cases.append((prev_id, ad_id, ext, s1, s2, length))
    return cases


def verify(machine, calls, buf_ptr, case, claim=None):
    prev_id, ad_id, ext, s1, s2, length = case
    mu = machine.mu
    machine.w32(ADDR_LAST_ID, prev_id)
    payload = struct.pack("<IIQ", ad_id, ext, 0x0102030405060708) + s1 + b"\x00" + s2 + b"\x00"
    mu.mem_write(buf_ptr, payload)
    calls.clear()

    saved = {r: mu.reg_read(r) for r in (UC_X86_REG_EBX, UC_X86_REG_ESI, UC_X86_REG_EDI, UC_X86_REG_EBP)}
    esp0 = emu.STACK + emu.STACK_SIZE - 0x1000

    eax = machine.call(FUNC, ecx=buf_ptr, edx=length, limit=CALL_LIMIT)

    want_ret, want_id, want_calls = simulate(buf_ptr, prev_id, ad_id, ext, s1, s2, length, claim)
    diffs = []
    if eax != want_ret:
        diffs.append(f"eax={eax:#x} want {want_ret:#x}")
    if machine.r32(ADDR_LAST_ID) != want_id:
        diffs.append(f"last_id={machine.r32(ADDR_LAST_ID):#x} want {want_id:#x}")
    if calls != want_calls:
        diffs.append(f"calls={calls} want {want_calls}")
    for r, v in saved.items():
        if mu.reg_read(r) != v:
            diffs.append(f"clobbered reg {r}")
    if mu.reg_read(UC_X86_REG_ESP) != esp0:
        diffs.append(f"ESP={mu.reg_read(UC_X86_REG_ESP):#x} want {esp0:#x}")
    if mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        diffs.append(f"EIP={mu.reg_read(UC_X86_REG_EIP):#x}")
    if diffs:
        raise CaseFailure("; ".join(diffs))


def run_suite(machine, calls, buf_ptr, cases, claim=None):
    for case in cases:
        verify(machine, calls, buf_ptr, case, claim)


def main():
    ap = argparse.ArgumentParser(description="Oracle for FUN_00521150 (bnet_sid_15_ad_banner)")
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
        calls.append((
            e.mu.reg_read(UC_X86_REG_ECX),
            e.mu.reg_read(UC_X86_REG_EDX),
            e.arg(0), e.arg(1), e.arg(2), e.arg(3), e.arg(4),
        ))
        return 0

    machine.hook(CALLEE, on_callee, 5)
    buf_ptr = machine.alloc(0x100)
    cases = build_cases(args.count, args.seed)
    run_suite(machine, calls, buf_ptr, cases)
    print(f"FUN_00521150 (bnet_sid_15_ad_banner): {len(cases)} cases ok")

    if args.mutation_check:
        escaped = []
        for claim in CLAIMS:
            try:
                run_suite(machine, calls, buf_ptr, cases, claim=claim)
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
