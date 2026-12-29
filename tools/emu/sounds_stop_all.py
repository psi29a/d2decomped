# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00481830 (sounds_stop_all) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python sounds_stop_all.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_00481830

FUN_00481830 (10 bytes, 0x00481830..0x00481839) calls FUN_004df800 then
tail-jumps to FUN_004baab0, returning what the second call leaves in EAX.

Hooked, not claimed: FUN_004df800, FUN_004baab0. Checks game.exe only;
d2d is not compared.
"""
import argparse
import hashlib
import random
import sys
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x00481830
FIRST = 0x004DF800
SECOND = 0x004BAAB0
LIMIT = 10000

MUTANTS = ("swap_order", "skip_first", "skip_second", "return_first")


def check_sha256(exe_path):
    digest = hashlib.sha256(Path(exe_path).read_bytes()).hexdigest()
    if digest != GAME_SHA256:
        sys.exit(f"unexpected game.exe sha256: {digest}")


def model(r1, r2, mutant=None):
    if mutant == "swap_order":
        return r2 & 0xFFFFFFFF, [SECOND, FIRST]
    if mutant == "skip_first":
        return r2 & 0xFFFFFFFF, [SECOND]
    if mutant == "skip_second":
        return r1 & 0xFFFFFFFF, [FIRST]
    if mutant == "return_first":
        return r1 & 0xFFFFFFFF, [FIRST, SECOND]
    return r2 & 0xFFFFFFFF, [FIRST, SECOND]


def fixed_cases():
    return [
        (0, 1),
        (1, 0),
        (0x11111111, 0x22222222),
        (0xFFFFFFFF, 0x80000000),
    ]


def run_suite(engine, cases, mutant=None):
    log = []
    ret_box = [0, 0]

    def first_hook(_machine):
        log.append(FIRST)
        return ret_box[0]

    def second_hook(_machine):
        log.append(SECOND)
        return ret_box[1]

    engine.hook(FIRST, first_hook, 0)
    engine.hook(SECOND, second_hook, 0)
    failures = []
    for idx, (r1, r2) in enumerate(cases):
        log.clear()
        ret_box[0], ret_box[1] = r1, r2
        got_ret = engine.call(FUNC, limit=LIMIT) & 0xFFFFFFFF
        want_ret, want_log = model(r1, r2, mutant=mutant)
        if (got_ret, log) != (want_ret, want_log):
            failures.append((idx, (got_ret, list(log)), (want_ret, want_log)))
    return failures


def main():
    parser = argparse.ArgumentParser(description="Verify FUN_00481830 (sounds_stop_all)")
    parser.add_argument("--exe", required=True, help="Path to stock 1.14d game.exe")
    parser.add_argument("--count", type=int, default=64, help="Number of random cases")
    parser.add_argument("--seed", type=int, default=1, help="PRNG seed")
    parser.add_argument("--mutation-check", action="store_true", help="Verify model mutants fail")
    args = parser.parse_args()

    check_sha256(args.exe)
    engine = emu.Emu(args.exe)
    rng = random.Random(args.seed)
    fixed = fixed_cases()
    rand = [(rng.getrandbits(32), rng.getrandbits(32)) for _ in range(args.count)]
    cases = fixed + rand

    failures = run_suite(engine, cases)
    if failures:
        print(f"FAIL sounds_stop_all: {len(failures)}/{len(cases)} mismatches, first={failures[0]}")
        return 1

    if args.mutation_check:
        for mutant in MUTANTS:
            mfail = run_suite(engine, fixed, mutant=mutant)
            if not mfail:
                print(f"FAIL sounds_stop_all: mutant {mutant} escaped fixed cases")
                return 1

    print(f"PASS sounds_stop_all: {len(cases)} cases ({len(fixed)} fixed + {len(rand)} random)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
