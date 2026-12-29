# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0045de50 (s2c_98_handler) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python s2c_98_handler.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_0045de50

FUN_0045de50 (37 bytes, 0x0045de50..0x0045de74, fastcall ECX=packet) copies
7 bytes from [ECX..ECX+7] (dword +0, word +4, byte +6) into a local stack
buffer, calls FUN_004b1240 with ECX pointing to that stack copy, and returns
its EAX.

Hooked, not claimed: FUN_004b1240. Checks game.exe only; d2d is not compared.
"""
import argparse
import hashlib
import random
import sys
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x0045DE50
CALLEE = 0x004B1240
LIMIT = 10000

MUTANTS = ("drop_byte6", "drop_word4", "pass_original_ptr", "wrong_ret")


def check_sha256(exe_path):
    digest = hashlib.sha256(Path(exe_path).read_bytes()).hexdigest()
    if digest != GAME_SHA256:
        sys.exit(f"unexpected game.exe sha256: {digest}")


def model(payload, ret_val, mutant=None):
    copied = bytearray(payload)
    is_copy = True
    ret = ret_val & 0xFFFFFFFF
    if mutant == "drop_byte6":
        copied[6] ^= 0xFF
    elif mutant == "drop_word4":
        copied[4] ^= 0xFF
    elif mutant == "pass_original_ptr":
        is_copy = False
    elif mutant == "wrong_ret":
        ret = (ret ^ 1) & 0xFFFFFFFF
    return ret, [(is_copy, bytes(copied))]


def fixed_cases():
    return [
        (bytes([0x98, 0, 0, 0, 0, 0, 0]), 0),
        (bytes([0x98, 1, 2, 3, 4, 5, 6]), 1),
        (bytes([0x98, 0xFF, 0xFE, 0xFD, 0xFC, 0xFB, 0xFA]), 0x12345678),
        (bytes([0x98, 0x80, 0x00, 0x7F, 0x55, 0xAA, 0x33]), 0xFFFFFFFF),
    ]


def run_suite(engine, cases, mutant=None):
    log = []
    ret_box = [0]
    pkt_buf = engine.alloc(16)

    def callee_hook(machine):
        ptr = machine.mu.reg_read(UC_X86_REG_ECX) & 0xFFFFFFFF
        log.append((ptr != pkt_buf, machine.read(ptr, 7)))
        return ret_box[0]

    engine.hook(CALLEE, callee_hook, 0)
    failures = []
    for idx, (payload, ret_val) in enumerate(cases):
        log.clear()
        ret_box[0] = ret_val
        engine.mu.mem_write(pkt_buf, payload + bytes([0xCC]) * 9)
        got_ret = engine.call(FUNC, ecx=pkt_buf, limit=LIMIT) & 0xFFFFFFFF
        want_ret, want_log = model(payload, ret_val, mutant=mutant)
        if (got_ret, log) != (want_ret, want_log):
            failures.append((idx, (got_ret, list(log)), (want_ret, want_log)))
    return failures


def main():
    parser = argparse.ArgumentParser(description="Verify FUN_0045de50 (s2c_98_handler)")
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
        (bytes([0x98] + [rng.getrandbits(8) for _ in range(6)]), rng.getrandbits(32))
        for _ in range(args.count)
    ]
    cases = fixed + rand

    failures = run_suite(engine, cases)
    if failures:
        print(f"FAIL s2c_98_handler: {len(failures)}/{len(cases)} mismatches, first={failures[0]}")
        return 1

    if args.mutation_check:
        for mutant in MUTANTS:
            mfail = run_suite(engine, fixed, mutant=mutant)
            if not mfail:
                print(f"FAIL s2c_98_handler: mutant {mutant} escaped fixed cases")
                return 1

    print(f"PASS s2c_98_handler: {len(cases)} cases ({len(fixed)} fixed + {len(rand)} random)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
