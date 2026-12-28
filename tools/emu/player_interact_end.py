# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00567330 (player_interact_end) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python player_interact_end.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_00567330

FUN_00567330 (23 bytes, 0x00567330..0x00567346, fastcall ECX=game, EDX=unit)
calls FUN_00554190(unit) (stdcall ret 4) and then tail-jumps to
FUN_0055fa40(ECX=game, EDX=unit), returning the second call's EAX.

Hooked, not claimed: FUN_00554190, FUN_0055fa40. Checks game.exe only;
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
FUNC = 0x00567330
FIRST = 0x00554190
SECOND = 0x0055FA40
LIMIT = 10000

MUTANTS = ("pass_game_to_first", "swap_second_args", "skip_first", "return_first")


def check_sha256(exe_path):
    digest = hashlib.sha256(Path(exe_path).read_bytes()).hexdigest()
    if digest != GAME_SHA256:
        sys.exit(f"unexpected game.exe sha256: {digest}")


def model(game, unit, r1, r2, mutant=None):
    g = game & 0xFFFFFFFF
    u = unit & 0xFFFFFFFF
    if mutant == "pass_game_to_first":
        return r2 & 0xFFFFFFFF, [(FIRST, g), (SECOND, g, u)]
    if mutant == "swap_second_args":
        return r2 & 0xFFFFFFFF, [(FIRST, u), (SECOND, u, g)]
    if mutant == "skip_first":
        return r2 & 0xFFFFFFFF, [(SECOND, g, u)]
    if mutant == "return_first":
        return r1 & 0xFFFFFFFF, [(FIRST, u), (SECOND, g, u)]
    return r2 & 0xFFFFFFFF, [(FIRST, u), (SECOND, g, u)]


def fixed_cases():
    return [
        (0, 0, 1, 2),
        (0x20001000, 0x20002000, 0xAAAA, 0xBBBB),
        (0xDEADBEEF, 0xCAFEBABE, 0xFFFFFFFF, 0),
        (1, 2, 0x12345678, 0x87654321),
    ]


def run_suite(engine, cases, mutant=None):
    log = []
    ret_box = [0, 0]

    def first_hook(machine):
        log.append((FIRST, machine.arg(0) & 0xFFFFFFFF))
        return ret_box[0]

    def second_hook(machine):
        log.append((
            SECOND,
            machine.mu.reg_read(UC_X86_REG_ECX) & 0xFFFFFFFF,
            machine.mu.reg_read(UC_X86_REG_EDX) & 0xFFFFFFFF,
        ))
        return ret_box[1]

    engine.hook(FIRST, first_hook, 1)
    engine.hook(SECOND, second_hook, 0)
    failures = []
    for idx, (game, unit, r1, r2) in enumerate(cases):
        log.clear()
        ret_box[0], ret_box[1] = r1, r2
        got_ret = engine.call(FUNC, ecx=game, edx=unit, limit=LIMIT) & 0xFFFFFFFF
        want_ret, want_log = model(game, unit, r1, r2, mutant=mutant)
        if (got_ret, log) != (want_ret, want_log):
            failures.append((idx, (got_ret, list(log)), (want_ret, want_log)))
    return failures


def main():
    parser = argparse.ArgumentParser(description="Verify FUN_00567330 (player_interact_end)")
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
        print(f"FAIL player_interact_end: {len(failures)}/{len(cases)} mismatches, first={failures[0]}")
        return 1

    if args.mutation_check:
        for mutant in MUTANTS:
            mfail = run_suite(engine, fixed, mutant=mutant)
            if not mfail:
                print(f"FAIL player_interact_end: mutant {mutant} escaped fixed cases")
                return 1

    print(f"PASS player_interact_end: {len(cases)} cases ({len(fixed)} fixed + {len(rand)} random)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
