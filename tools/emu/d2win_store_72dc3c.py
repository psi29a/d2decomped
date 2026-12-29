# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_004fa410 (d2win_store_72dc3c) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python d2win_store_72dc3c.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_004fa410

FUN_004fa410 (15 bytes, 0x004fa410..0x004fa41e, stdcall ret 4, no callees)
stores its stack argument into DAT_0072dc3c and leaves the stored value in EAX.

No callees are hooked. Checks game.exe only; d2d is not compared.
"""
import argparse
import hashlib
import random
import sys
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x004FA410
GLOBAL = 0x0072DC3C
LIMIT = 10000

MUTANTS = ("drop_store", "mask_low16", "corrupt_neighbor", "wrong_eax")


def check_sha256(exe_path):
    digest = hashlib.sha256(Path(exe_path).read_bytes()).hexdigest()
    if digest != GAME_SHA256:
        sys.exit(f"unexpected game.exe sha256: {digest}")


def model(init_val, arg_val, before_val, after_val, mutant=None):
    stored = arg_val & 0xFFFFFFFF
    eax = stored
    nb_before = before_val & 0xFFFFFFFF
    nb_after = after_val & 0xFFFFFFFF
    if mutant == "drop_store":
        stored = init_val & 0xFFFFFFFF
    elif mutant == "mask_low16":
        stored = arg_val & 0xFFFF
    elif mutant == "corrupt_neighbor":
        nb_after = (nb_after ^ 1) & 0xFFFFFFFF
    elif mutant == "wrong_eax":
        eax = (eax ^ 1) & 0xFFFFFFFF
    return eax, stored, nb_before, nb_after


def fixed_cases():
    return [
        (0x11111111, 0, 0xAAAAAAAA, 0xBBBBBBBB),
        (0, 1, 0x12345678, 0x87654321),
        (0xDEADBEEF, 0xCAFEBABE, 0x55555555, 0xCCCCCCCC),
        (0x00010000, 0xFFFFFFFF, 0, 0),
        (0xFFFFFFFF, 0x80000000, 0x13579BDF, 0x2468ACE0),
    ]


def run_suite(engine, cases, mutant=None):
    failures = []
    for idx, (init_val, arg_val, before_val, after_val) in enumerate(cases):
        engine.w32(GLOBAL - 4, before_val)
        engine.w32(GLOBAL, init_val)
        engine.w32(GLOBAL + 4, after_val)
        got_eax = engine.call(FUNC, arg_val, limit=LIMIT) & 0xFFFFFFFF
        got = (got_eax, engine.r32(GLOBAL), engine.r32(GLOBAL - 4), engine.r32(GLOBAL + 4))
        want = model(init_val, arg_val, before_val, after_val, mutant=mutant)
        if got != want:
            failures.append((idx, got, want))
    return failures


def main():
    parser = argparse.ArgumentParser(description="Verify FUN_004fa410 (d2win_store_72dc3c)")
    parser.add_argument("--exe", required=True, help="Path to stock 1.14d game.exe")
    parser.add_argument("--count", type=int, default=64, help="Number of random cases")
    parser.add_argument("--seed", type=int, default=1, help="PRNG seed")
    parser.add_argument("--mutation-check", action="store_true", help="Verify model mutants fail")
    args = parser.parse_args()

    check_sha256(args.exe)
    engine = emu.Emu(args.exe)
    rng = random.Random(args.seed)
    fixed = fixed_cases()
    rand = [
        (rng.getrandbits(32), rng.getrandbits(32), rng.getrandbits(32), rng.getrandbits(32))
        for _ in range(args.count)
    ]
    cases = fixed + rand

    failures = run_suite(engine, cases)
    if failures:
        print(f"FAIL d2win_store_72dc3c: {len(failures)}/{len(cases)} mismatches, first={failures[0]}")
        return 1

    if args.mutation_check:
        for mutant in MUTANTS:
            mfail = run_suite(engine, fixed, mutant=mutant)
            if not mfail:
                print(f"FAIL d2win_store_72dc3c: mutant {mutant} escaped fixed cases")
                return 1

    print(f"PASS d2win_store_72dc3c: {len(cases)} cases ({len(fixed)} fixed + {len(rand)} random)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
