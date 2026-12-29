# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00568760 (trade_cancel_both) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python trade_cancel_both.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_00568760

FUN_00568760 (5 bytes, 0x00568760..0x00568764) is a tail-jump thunk:

    00568760  JMP 0x00568640

Hooked, not claimed: FUN_00568640 (the target body). Checks game.exe only;
d2d is not compared.
"""
import argparse
import hashlib
import random
import sys
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x00568760
TARGET = 0x00568640
LIMIT = 10000

MUTANTS = ("wrong_target", "drop_ecx", "drop_edx", "wrong_ret")


def check_sha256(exe_path):
    digest = hashlib.sha256(Path(exe_path).read_bytes()).hexdigest()
    if digest != GAME_SHA256:
        sys.exit(f"unexpected game.exe sha256: {digest}")


def model(ecx, edx, ret_val, mutant=None):
    target = TARGET + 4 if mutant == "wrong_target" else TARGET
    got_ecx = 0 if mutant == "drop_ecx" else ecx
    got_edx = 0 if mutant == "drop_edx" else edx
    got_ret = (ret_val ^ 1) if mutant == "wrong_ret" else ret_val
    return got_ret & 0xFFFFFFFF, [(target, got_ecx & 0xFFFFFFFF, got_edx & 0xFFFFFFFF)]


def fixed_cases():
    return [
        (0, 0, 0),
        (0x20001000, 0x20002000, 1),
        (0xDEADBEEF, 0xCAFEBABE, 0xFFFFFFFF),
        (0x80000000, 0x7FFFFFFF, 0x55AA55AA),
    ]


def run_suite(engine, cases, mutant=None):
    log = []
    ret_box = [0]

    def target_hook(machine):
        log.append((
            TARGET,
            machine.mu.reg_read(UC_X86_REG_ECX) & 0xFFFFFFFF,
            machine.mu.reg_read(UC_X86_REG_EDX) & 0xFFFFFFFF,
        ))
        return ret_box[0]

    engine.hook(TARGET, target_hook, 0)
    failures = []
    for idx, (ecx, edx, ret_val) in enumerate(cases):
        log.clear()
        ret_box[0] = ret_val
        got_ret = engine.call(FUNC, ecx=ecx, edx=edx, limit=LIMIT) & 0xFFFFFFFF
        want_ret, want_log = model(ecx, edx, ret_val, mutant=mutant)
        if (got_ret, log) != (want_ret, want_log):
            failures.append((idx, (got_ret, list(log)), (want_ret, want_log)))
    return failures


def main():
    parser = argparse.ArgumentParser(description="Verify FUN_00568760 (trade_cancel_both)")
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
        (rng.getrandbits(32), rng.getrandbits(32), rng.getrandbits(32))
        for _ in range(args.count)
    ]
    cases = fixed + rand

    failures = run_suite(engine, cases)
    if failures:
        print(f"FAIL trade_cancel_both: {len(failures)}/{len(cases)} mismatches, first={failures[0]}")
        return 1

    if args.mutation_check:
        for mutant in MUTANTS:
            mfail = run_suite(engine, fixed, mutant=mutant)
            if not mfail:
                print(f"FAIL trade_cancel_both: mutant {mutant} escaped fixed cases")
                return 1

    print(f"PASS trade_cancel_both: {len(cases)} cases ({len(fixed)} fixed + {len(rand)} random)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
