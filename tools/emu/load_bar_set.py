# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00478130 (load_bar_set) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python load_bar_set.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_00478130

FUN_00478130 (30 bytes, 0x00478130..0x0047814d, fastcall ECX=done, EDX=total,
no callees) computes the loading bar fill stored in DAT_007bb3b4:
- when total == 0, stores 0;
- otherwise shifts done left by 8 (32-bit wrap) and performs signed 32-bit
  truncating division by total (CDQ + IDIV), storing the quotient in DAT_007bb3b4.

No callees are hooked. Cases avoid the x86 IDIV overflow pair
(shifted == -2^31, total == -1). Checks game.exe only; d2d is not compared.
"""
import argparse
import hashlib
import random
import sys
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x00478130
GLOBAL = 0x007BB3B4
LIMIT = 10000

MUTANTS = ("floor_div", "wrong_shift", "skip_zero_write", "unsigned_div")


def check_sha256(exe_path):
    digest = hashlib.sha256(Path(exe_path).read_bytes()).hexdigest()
    if digest != GAME_SHA256:
        sys.exit(f"unexpected game.exe sha256: {digest}")


def s32(v):
    v &= 0xFFFFFFFF
    return v - 0x100000000 if v >= 0x80000000 else v


def trunc_div(a, b):
    q = abs(a) // abs(b)
    return -q if (a < 0) ^ (b < 0) else q


def model(init_val, done, total, mutant=None):
    if total == 0:
        if mutant == "skip_zero_write":
            return init_val & 0xFFFFFFFF
        return 0
    shift = 7 if mutant == "wrong_shift" else 8
    num_u = (done << shift) & 0xFFFFFFFF
    if mutant == "unsigned_div":
        return (num_u // (total & 0xFFFFFFFF)) & 0xFFFFFFFF
    num = s32(num_u)
    den = s32(total)
    if mutant == "floor_div":
        return (num // den) & 0xFFFFFFFF
    return trunc_div(num, den) & 0xFFFFFFFF


def fixed_cases():
    return [
        (0xDEADBEEF, 0, 0),
        (0x12345678, 5, 0),
        (0, 0, 10),
        (0, 1, 2),
        (0, 10, 10),
        (0, 3, 4),
        (0, -1, 3),         # negative trunc-toward-zero vs floor_div
        (0, 1, -3),         # negative divisor
        (0, -5, -2),        # both negative
        (0, 0x00800000, 2), # wraps to -2^31 after << 8
    ]


def run_suite(engine, cases, mutant=None):
    failures = []
    for idx, (init_val, done, total) in enumerate(cases):
        engine.w32(GLOBAL, init_val)
        engine.call(FUNC, ecx=done & 0xFFFFFFFF, edx=total & 0xFFFFFFFF, limit=LIMIT)
        got = engine.r32(GLOBAL)
        want = model(init_val, done, total, mutant=mutant)
        if got != want:
            failures.append((idx, (done, total), got, want))
    return failures


def main():
    parser = argparse.ArgumentParser(description="Verify FUN_00478130 (load_bar_set)")
    parser.add_argument("--exe", required=True, help="Path to stock 1.14d game.exe")
    parser.add_argument("--count", type=int, default=100, help="Number of random cases")
    parser.add_argument("--seed", type=int, default=1, help="PRNG seed")
    parser.add_argument("--mutation-check", action="store_true", help="Verify model mutants fail")
    args = parser.parse_args()

    check_sha256(args.exe)
    engine = emu.Emu(args.exe)
    rng = random.Random(args.seed)
    fixed = fixed_cases()
    rand = []
    while len(rand) < args.count:
        init_val = rng.getrandbits(32)
        done = rng.randint(-0x7FFFFF, 0x7FFFFF)
        total = rng.choice([0, rng.randint(-10000, 10000)])
        if s32((done << 8) & 0xFFFFFFFF) == -0x80000000 and s32(total) == -1:
            continue
        rand.append((init_val, done, total))
    cases = fixed + rand

    failures = run_suite(engine, cases)
    if failures:
        print(f"FAIL load_bar_set: {len(failures)}/{len(cases)} mismatches, first={failures[0]}")
        return 1

    if args.mutation_check:
        for mutant in MUTANTS:
            mfail = run_suite(engine, fixed, mutant=mutant)
            if not mfail:
                print(f"FAIL load_bar_set: mutant {mutant} escaped fixed cases")
                return 1

    print(f"PASS load_bar_set: {len(cases)} cases ({len(fixed)} fixed + {len(rand)} random)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
