# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_004f2590 (client_skill_4f2450_thunk) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python client_skill_4f2450_thunk.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_004f2590

FUN_004f2590 (9 bytes, 0x004f2590..0x004f2598) opens and closes a trivial
frame and tail-jumps to FUN_004f2450, forwarding fastcall (ECX=unit,
EDX=skill_id, stack[0]=level, ret 4) and returning its EAX.

Hooked, not claimed: FUN_004f2450. Checks game.exe only; d2d is not compared.
"""
import argparse
import hashlib
import random
import sys
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x004F2590
TARGET = 0x004F2450
LIMIT = 10000

MUTANTS = ("wrong_target", "drop_ecx", "drop_edx", "drop_level", "wrong_ret")


def check_sha256(exe_path):
    digest = hashlib.sha256(Path(exe_path).read_bytes()).hexdigest()
    if digest != GAME_SHA256:
        sys.exit(f"unexpected game.exe sha256: {digest}")


def model(unit, skill_id, level, ret_val, mutant=None):
    target = TARGET + 4 if mutant == "wrong_target" else TARGET
    u = 0 if mutant == "drop_ecx" else unit & 0xFFFFFFFF
    s = 0 if mutant == "drop_edx" else skill_id & 0xFFFFFFFF
    lvl = 0 if mutant == "drop_level" else level & 0xFFFFFFFF
    ret = (ret_val ^ 1) & 0xFFFFFFFF if mutant == "wrong_ret" else ret_val & 0xFFFFFFFF
    return ret, [(target, u, s, lvl)]


def fixed_cases():
    return [
        (0, 0, 0, 0),
        (0x20001000, 36, 1, 1),
        (0xDEADBEEF, 0x123, 20, 0),
        (0x80000000, 0xFFFF, 0xFFFFFFFF, 0xCAFEBABE),
    ]


def run_suite(engine, cases, mutant=None):
    log = []
    ret_box = [0]

    def target_hook(machine):
        log.append((
            TARGET,
            machine.mu.reg_read(UC_X86_REG_ECX) & 0xFFFFFFFF,
            machine.mu.reg_read(UC_X86_REG_EDX) & 0xFFFFFFFF,
            machine.arg(0) & 0xFFFFFFFF,
        ))
        return ret_box[0]

    engine.hook(TARGET, target_hook, 1)
    failures = []
    for idx, (unit, skill_id, level, ret_val) in enumerate(cases):
        log.clear()
        ret_box[0] = ret_val
        got_ret = engine.call(FUNC, level, ecx=unit, edx=skill_id, limit=LIMIT) & 0xFFFFFFFF
        want_ret, want_log = model(unit, skill_id, level, ret_val, mutant=mutant)
        if (got_ret, log) != (want_ret, want_log):
            failures.append((idx, (got_ret, list(log)), (want_ret, want_log)))
    return failures


def main():
    parser = argparse.ArgumentParser(description="Verify FUN_004f2590 (client_skill_4f2450_thunk)")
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
        print(f"FAIL client_skill_4f2450_thunk: {len(failures)}/{len(cases)} mismatches, first={failures[0]}")
        return 1

    if args.mutation_check:
        for mutant in MUTANTS:
            mfail = run_suite(engine, fixed, mutant=mutant)
            if not mfail:
                print(f"FAIL client_skill_4f2450_thunk: mutant {mutant} escaped fixed cases")
                return 1

    print(f"PASS client_skill_4f2450_thunk: {len(cases)} cases ({len(fixed)} fixed + {len(rand)} random)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
