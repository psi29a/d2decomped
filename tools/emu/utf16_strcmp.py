#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_005264f0: Unsigned UTF-16 NUL-terminated string comparator.

    cd tools/emu && .venv/bin/python utf16_strcmp.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 005264f0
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
FUNC = 0x005264F0
CALL_LIMIT = 50000

CLAIMS = (
    "signed_compare",
    "swap_order",
    "return_diff_not_sign",
    "ignore_high_byte",
    "stop_on_first_word",
    "equal_returns_one",
)


class CaseFailure(Exception):
    pass


def simulate(s1, s2, claim=None):
    if claim == "swap_order":
        s1, s2 = s2, s1
    n = min(len(s1), len(s2))
    limit = min(1, n) if claim == "stop_on_first_word" else n
    for i in range(limit):
        a, b = s1[i], s2[i]
        if claim == "ignore_high_byte":
            a &= 0xFF
            b &= 0xFF
        if a != b:
            if claim == "signed_compare":
                sa = a - 0x10000 if a >= 0x8000 else a
                sb = b - 0x10000 if b >= 0x8000 else b
                return 0xFFFFFFFF if sa < sb else 1
            if claim == "return_diff_not_sign":
                return (a - b) & 0xFFFFFFFF
            return 0xFFFFFFFF if a < b else 1
    if claim == "stop_on_first_word" and len(s1) != len(s2) and n >= 1:
        return 0
    if len(s1) < len(s2):
        return 0xFFFFFFFF
    if len(s1) > len(s2):
        return 1
    return 1 if claim == "equal_returns_one" else 0


def fixed_cases():
    return [
        ([], []),
        ([], [0x0041]),
        ([0x0041], []),
        ([0x0041, 0x0042], [0x0041, 0x0042]),
        ([0x0041, 0x0042], [0x0041, 0x0045]),
        ([0x0141], [0x0241]),
        ([0x7FFF], [0x8000]),
        ([0x8000], [0x0041]),
    ]


def build_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    while len(cases) < count:
        ln = rng.randrange(0, 12)
        base = [rng.choice((0x41, 0x42, 0x7FFF, 0x8000, rng.randrange(1, 0xFFFF))) for _ in range(ln)]
        other = list(base)
        mode = rng.randrange(0, 4)
        if mode == 1 and other:
            idx = rng.randrange(0, len(other))
            other[idx] = rng.randrange(1, 0xFFFF)
        elif mode == 2:
            other.append(rng.randrange(1, 0xFFFF))
        elif mode == 3 and other:
            other.pop()
        cases.append((base, other))
    return cases


def verify(machine, bufs, case, claim=None):
    b1, b2 = bufs
    s1, s2 = case
    mu = machine.mu
    mu.mem_write(b1, struct.pack(f"<{len(s1) + 1}H", *s1, 0))
    mu.mem_write(b2, struct.pack(f"<{len(s2) + 1}H", *s2, 0))

    saved = {r: mu.reg_read(r) for r in (UC_X86_REG_EBX, UC_X86_REG_ESI, UC_X86_REG_EDI, UC_X86_REG_EBP)}
    esp0 = emu.STACK + emu.STACK_SIZE - 0x1000

    got = machine.call(FUNC, ecx=b1, edx=b2, limit=CALL_LIMIT)
    want = simulate(s1, s2, claim)
    diffs = []
    if got != want:
        diffs.append(f"ret={got:#x} want {want:#x} for {s1} vs {s2}")
    for r, v in saved.items():
        if mu.reg_read(r) != v:
            diffs.append(f"clobbered reg {r}")
    if mu.reg_read(UC_X86_REG_ESP) != esp0:
        diffs.append(f"ESP={mu.reg_read(UC_X86_REG_ESP):#x} want {esp0:#x}")
    if mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        diffs.append(f"EIP={mu.reg_read(UC_X86_REG_EIP):#x}")
    if diffs:
        raise CaseFailure("; ".join(diffs))


def run_suite(machine, bufs, cases, claim=None):
    for case in cases:
        verify(machine, bufs, case, claim)


def main():
    ap = argparse.ArgumentParser(description="Oracle for FUN_005264f0 (utf16_strcmp)")
    ap.add_argument("--exe", required=True, help="path to stock 1.14d Game.exe")
    ap.add_argument("--count", type=int, default=40, help="minimum total cases to run")
    ap.add_argument("--seed", type=int, default=20261222, help="PRNG seed")
    ap.add_argument("--mutation-check", action="store_true", help="verify planted model bugs fail")
    args = ap.parse_args()

    digest = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    if digest != GAME_SHA256:
        raise SystemExit(f"unexpected exe sha256: {digest}")

    machine = emu.Emu(args.exe)
    bufs = (machine.alloc(0x100), machine.alloc(0x100))
    cases = build_cases(args.count, args.seed)
    run_suite(machine, bufs, cases)
    print(f"FUN_005264f0 (utf16_strcmp): {len(cases)} cases ok")

    if args.mutation_check:
        escaped = []
        for claim in CLAIMS:
            try:
                run_suite(machine, bufs, cases, claim=claim)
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
