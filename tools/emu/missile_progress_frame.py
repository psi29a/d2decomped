#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_004cc950: map a missile progress value to a 1..12 frame index.

    cd tools/emu && .venv/bin/python missile_progress_frame.py \
        --exe /path/to/game.exe --mutation-check

Disassembly (0x004cc950..0x004cc997, 72 bytes, plain RET, no calls):
- Inputs: EAX = signed 32-bit progress value, ECX = pointer to a record whose
  signed 16-bit field at +0x96 is only read when EAX >= 0x55 (85).
- EAX < 30 (0x1e): returns 1.
- 30 <= EAX < 85 (0x55): returns trunc_div(EAX - 15, 4) (range 3..17).
- EAX >= 85: loads lim = *(int16_t*)(ECX + 0x96), ramp = lim - 50 (0x32):
  - EAX < ramp: returns 12 (0xc).
  - ramp <= EAX < lim: returns 12 - trunc_div(EAX - ramp, 4).
  - EAX >= lim: returns 1.
- No memory writes; callee-saved registers and ESP are preserved.

# gaps-runs: 004cc950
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
FUNC = 0x004CC950
REC_SIZE = 0xA0
LIMIT_OFF = 0x96
CALL_LIMIT = 50000

CLAIMS = (
    "low_thresh_off_by_one",
    "mid_thresh_off_by_one",
    "mid_offset_wrong",
    "plateau_wrong",
    "ramp_span_wrong",
    "tail_sign_wrong",
    "unsigned_limit_read",
    "fallback_zero",
)


class CaseFailure(Exception):
    pass


def s32(v):
    v &= 0xFFFFFFFF
    return v - 0x100000000 if v >= 0x80000000 else v


def trunc_div4(x):
    return int(x / 4)


def simulate(progress, limit16, claim=None):
    p = s32(progress)
    low_t = 31 if claim == "low_thresh_off_by_one" else 30
    mid_t = 86 if claim == "mid_thresh_off_by_one" else 85
    if p < low_t:
        return 0 if claim == "fallback_zero" else 1
    if p < mid_t:
        off = 16 if claim == "mid_offset_wrong" else 15
        return trunc_div4(p - off) & 0xFFFFFFFF
    lim = (limit16 & 0xFFFF) if claim == "unsigned_limit_read" else (
        (limit16 & 0xFFFF) - 0x10000 if (limit16 & 0x8000) else (limit16 & 0xFFFF)
    )
    span = 49 if claim == "ramp_span_wrong" else 50
    ramp = lim - span
    plateau = 11 if claim == "plateau_wrong" else 12
    if p < ramp:
        return plateau & 0xFFFFFFFF
    if p < lim:
        step = trunc_div4(p - ramp)
        val = (plateau + step) if claim == "tail_sign_wrong" else (plateau - step)
        return val & 0xFFFFFFFF
    return 0 if claim == "fallback_zero" else 1


def fixed_cases():
    return [
        (-100, 200),
        (0, 200),
        (29, 200),
        (30, 200),
        (31, 200),
        (84, 200),
        (85, 200),
        (149, 200),
        (150, 200),
        (154, 200),
        (199, 200),
        (200, 200),
        (85, 100),
        (90, -10),
        (100, 0x7FFF),
    ]


def build_cases(count, seed):
    cases = list(fixed_cases())
    rng = random.Random(seed)
    extra = max(0, count - len(cases))
    for _ in range(extra):
        progress = rng.choice([
            rng.randint(-50, 250),
            rng.randint(0, 400),
            rng.randint(-2000, 2000),
        ])
        limit16 = rng.randint(-500, 2000)
        cases.append((progress, limit16))
    return cases


def verify(machine, rec_addr, progress, limit16, claim=None):
    pat = bytes(((i * 37 + 11) & 0xFF) for i in range(REC_SIZE))
    machine.mu.mem_write(rec_addr, pat)
    machine.mu.mem_write(rec_addr + LIMIT_OFF, struct.pack('<H', limit16 & 0xFFFF))
    before = bytes(machine.mu.mem_read(rec_addr, REC_SIZE))
    want = simulate(progress, limit16, claim)
    esp0 = emu.STACK + emu.STACK_SIZE - 0x1000
    got = machine.call(
        FUNC,
        ecx=rec_addr,
        limit=CALL_LIMIT,
        regs={"eax": progress & 0xFFFFFFFF},
    )
    diffs = []
    if got != want:
        diffs.append(f"EAX={got:#x} want {want:#x} (progress={progress}, limit16={limit16})")
    after = bytes(machine.mu.mem_read(rec_addr, REC_SIZE))
    if after != before:
        diffs.append("record memory modified")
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


def run_suite(machine, rec_addr, cases, claim=None):
    for progress, limit16 in cases:
        verify(machine, rec_addr, progress, limit16, claim)


def main():
    ap = argparse.ArgumentParser(description="Oracle for FUN_004cc950 (missile_progress_frame)")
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
    rec_addr = machine.alloc(REC_SIZE)
    cases = build_cases(args.count, args.seed)
    run_suite(machine, rec_addr, cases)
    print(f"FUN_004cc950 (missile_progress_frame): {len(cases)} cases ok")

    if args.mutation_check:
        escaped = []
        for claim in CLAIMS:
            try:
                run_suite(machine, rec_addr, cases, claim=claim)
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
