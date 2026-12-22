#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_004de6c0: snap (x, y) to multiples of 5 and call FUN_004de630 three times.

    cd tools/emu && .venv/bin/python grid5_step3_call.py \
        --exe /path/to/game.exe --mutation-check

Disassembly (0x004de6c0..0x004de72d, 110 bytes, thiscall RET 0x10, 1 callee):
- Inputs: ECX = object pointer, [EBP+0x8] = x, [EBP+0xc] = y,
  [EBP+0x10] = dx, [EBP+0x14] = dy.
- Computes bx = trunc_div(x, 5) * 5, by = trunc_div(y, 5) * 5 (signed 32-bit
  truncating division toward zero via magic 0x66666667).
- Calls FUN_004de630(this=ECX, bx, by), then (bx + dx, by + dy), then
  (bx + 2*dx, by + 2*dy). Each callee invocation cleans two stack words.

# gaps-runs: 004de6c0
"""

import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import (
    UC_X86_REG_EBP,
    UC_X86_REG_EBX,
    UC_X86_REG_ECX,
    UC_X86_REG_EDI,
    UC_X86_REG_EIP,
    UC_X86_REG_ESI,
    UC_X86_REG_ESP,
)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x004DE6C0
CALLEE = 0x004DE630
CALL_LIMIT = 50000

CLAIMS = (
    "floor_div_instead_of_trunc",
    "drop_third_call",
    "wrong_step2_multiplier",
    "swap_x_and_y",
    "swap_dx_and_dy",
    "wrong_this_ptr",
    "ret_cleanup_wrong",
)


class CaseFailure(Exception):
    pass


def s32(v):
    v &= 0xFFFFFFFF
    return v - 0x100000000 if v >= 0x80000000 else v


def div5(v, floor_mode=False):
    v = s32(v)
    return (v // 5) if floor_mode else int(v / 5)


def simulate(case, claim=None):
    this_ptr, x, y, dx, dy = case
    floor_mode = claim == "floor_div_instead_of_trunc"
    bx = s32(div5(x, floor_mode) * 5)
    by = s32(div5(y, floor_mode) * 5)
    if claim == "swap_x_and_y":
        bx, by = by, bx
    if claim == "swap_dx_and_dy":
        dx, dy = dy, dx
    t = (this_ptr ^ 4) if claim == "wrong_this_ptr" else this_ptr
    m2 = 3 if claim == "wrong_step2_multiplier" else 2
    calls = [
        (t & 0xFFFFFFFF, bx & 0xFFFFFFFF, by & 0xFFFFFFFF),
        (t & 0xFFFFFFFF, s32(bx + dx) & 0xFFFFFFFF, s32(by + dy) & 0xFFFFFFFF),
        (t & 0xFFFFFFFF, s32(bx + m2 * dx) & 0xFFFFFFFF, s32(by + m2 * dy) & 0xFFFFFFFF),
    ]
    if claim == "drop_third_call":
        calls.pop()
    return calls


def fixed_cases():
    return [
        (0x20010000, 14, 23, 5, -5),
        (0x20010040, -14, -23, 7, 11),
        (0x20010080, 0, 5, 1, 2),
        (0x200100C0, -1, -4, -3, 6),
        (0x20010100, 1000, -1001, 25, -30),
    ]


def build_cases(count, seed):
    cases = list(fixed_cases())
    rng = random.Random(seed)
    for _ in range(max(0, count - len(cases))):
        this_ptr = 0x20000000 + rng.randrange(0, 0x10000, 4)
        x = rng.randint(-5000, 5000)
        y = rng.randint(-5000, 5000)
        dx = rng.randint(-500, 500)
        dy = rng.randint(-500, 500)
        cases.append((this_ptr, x, y, dx, dy))
    return cases


def verify(machine, log, case, claim=None):
    this_ptr, x, y, dx, dy = case
    log.clear()
    want_calls = simulate(case, claim)
    esp0 = emu.STACK + emu.STACK_SIZE - 0x1000
    machine.call(
        FUNC,
        x & 0xFFFFFFFF,
        y & 0xFFFFFFFF,
        dx & 0xFFFFFFFF,
        dy & 0xFFFFFFFF,
        ecx=this_ptr,
        limit=CALL_LIMIT,
    )
    diffs = []
    if log != want_calls:
        diffs.append(f"calls={log} want {want_calls}")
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


def run_suite(machine, log, cases, claim=None):
    for case in cases:
        verify(machine, log, case, claim)


def main():
    ap = argparse.ArgumentParser(description="Oracle for FUN_004de6c0 (grid5_step3_call)")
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
    log = []

    def on_callee(e):
        log.append((e.mu.reg_read(UC_X86_REG_ECX), e.arg(0), e.arg(1)))
        return 0

    machine.hook(CALLEE, on_callee, 2)
    cases = build_cases(args.count, args.seed)
    run_suite(machine, log, cases)
    print(f"FUN_004de6c0 (grid5_step3_call): {len(cases)} cases ok")

    if args.mutation_check:
        escaped = []
        for claim in CLAIMS:
            try:
                run_suite(machine, log, cases, claim=claim)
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
