# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0063a790 (unit_in_state_set_154) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python unit_in_state_set_154.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_0063a790

FUN_0063a790 (28 bytes, 0x0063a790..0x0063a7ab, stdcall ret 4) loads the
data-tables pointer from DAT_00744304, reads the state-set pointer at offset
+0x154 into EBX, puts its stack argument (unit) in EAX, calls
FUN_0063a130 (state_words_intersect), restores EBX, and returns EAX.

Hooked, not claimed: FUN_0063a130. Checks game.exe only; d2d is not compared.
"""
import argparse
import hashlib
import random
import sys
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_EBX

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x0063A790
DATATBLS = 0x00744304
SET_OFF = 0x154
CALLEE = 0x0063A130
LIMIT = 10000

MUTANTS = ("wrong_offset", "swap_eax_ebx", "wrong_ret", "clobber_ebx")


def check_sha256(exe_path):
    digest = hashlib.sha256(Path(exe_path).read_bytes()).hexdigest()
    if digest != GAME_SHA256:
        sys.exit(f"unexpected game.exe sha256: {digest}")


def model(unit, set_ptr, ret_val, caller_ebx, mutant=None):
    u = unit & 0xFFFFFFFF
    s = set_ptr & 0xFFFFFFFF
    r = ret_val & 0xFFFFFFFF
    ebx_out = caller_ebx & 0xFFFFFFFF
    if mutant == "wrong_offset":
        s = (s ^ 0x10) & 0xFFFFFFFF
    elif mutant == "swap_eax_ebx":
        u, s = s, u
    elif mutant == "wrong_ret":
        r = (r ^ 1) & 0xFFFFFFFF
    elif mutant == "clobber_ebx":
        ebx_out = s
    return r, ebx_out, [(u, s)]


def fixed_cases():
    return [
        (0, 0, 0, 0x11223344),
        (0x20001000, 0x20009000, 1, 0x55667788),
        (0xDEADBEEF, 0xCAFEBABE, 0, 0xCAFE0001),
        (0x80000000, 0x7FFFFFFF, 1, 0xFFFFFFFF),
    ]


def run_suite(engine, cases, mutant=None):
    log = []
    ret_box = [0]
    tbl = engine.alloc(0x200)

    def callee_hook(machine):
        log.append((
            machine.mu.reg_read(UC_X86_REG_EAX) & 0xFFFFFFFF,
            machine.mu.reg_read(UC_X86_REG_EBX) & 0xFFFFFFFF,
        ))
        return ret_box[0]

    engine.hook(CALLEE, callee_hook, 0)
    engine.w32(DATATBLS, tbl)

    failures = []
    for idx, (unit, set_ptr, ret_val, caller_ebx) in enumerate(cases):
        log.clear()
        ret_box[0] = ret_val
        engine.w32(tbl + SET_OFF - 4, set_ptr ^ 0x10)
        engine.w32(tbl + SET_OFF, set_ptr)
        engine.w32(tbl + SET_OFF + 4, set_ptr ^ 0x20)
        got_ret = engine.call(FUNC, unit, regs={"ebx": caller_ebx}, limit=LIMIT) & 0xFFFFFFFF
        got_ebx = engine.mu.reg_read(UC_X86_REG_EBX) & 0xFFFFFFFF
        want = model(unit, set_ptr, ret_val, caller_ebx, mutant=mutant)
        if (got_ret, got_ebx, list(log)) != want:
            failures.append((idx, (got_ret, got_ebx, list(log)), want))
    return failures


def main():
    parser = argparse.ArgumentParser(description="Verify FUN_0063a790 (unit_in_state_set_154)")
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
        (rng.getrandbits(32), rng.getrandbits(32), rng.getrandbits(1), rng.getrandbits(32))
        for _ in range(args.count)
    ]
    cases = fixed + rand

    failures = run_suite(engine, cases)
    if failures:
        print(f"FAIL unit_in_state_set_154: {len(failures)}/{len(cases)} mismatches, first={failures[0]}")
        return 1

    if args.mutation_check:
        for mutant in MUTANTS:
            mfail = run_suite(engine, fixed, mutant=mutant)
            if not mfail:
                print(f"FAIL unit_in_state_set_154: mutant {mutant} escaped fixed cases")
                return 1

    print(f"PASS unit_in_state_set_154: {len(cases)} cases ({len(fixed)} fixed + {len(rand)} random)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
