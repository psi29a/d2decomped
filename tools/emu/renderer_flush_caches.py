# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_004f5d50 (renderer_flush_caches) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python renderer_flush_caches.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_004f5d50

FUN_004f5d50 (13 bytes, 0x004f5d50..0x004f5d5c) loads the active driver vtable
pointer from DAT_007c8cc0 and tail-jumps to slot +0xd4, returning its EAX.

Hooked, not claimed: synthetic driver vtable slot +0xd4. Checks game.exe only;
d2d is not compared.
"""
import argparse
import hashlib
import random
import sys
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x004F5D50
DRIVER_TABLE = 0x007C8CC0
SLOT_OFF = 0xD4
LIMIT = 10000

MUTANTS = ("wrong_slot", "invert_ret", "skip_call")


def check_sha256(exe_path):
    digest = hashlib.sha256(Path(exe_path).read_bytes()).hexdigest()
    if digest != GAME_SHA256:
        sys.exit(f"unexpected game.exe sha256: {digest}")


def make_slot_stub(engine, handler, nstack=0):
    addr = emu.STUB + 16 * (len(engine.slots) + 1)
    engine.slots[addr] = (f"slot_{addr:x}", lambda m: (handler(m), nstack))
    return addr


def model(ret_val, mutant=None):
    if mutant == "wrong_slot":
        return ret_val & 0xFFFFFFFF, [SLOT_OFF - 4]
    if mutant == "invert_ret":
        return (ret_val ^ 1) & 0xFFFFFFFF, [SLOT_OFF]
    if mutant == "skip_call":
        return ret_val & 0xFFFFFFFF, []
    return ret_val & 0xFFFFFFFF, [SLOT_OFF]


def fixed_cases():
    return [0, 1, 2, 0xFFFFFFFF, 0xCAFEBABE]


def run_suite(engine, cases, mutant=None):
    log = []
    ret_box = [0]
    table = engine.alloc(0x100)

    def make_handler(off):
        def _fn(_machine):
            log.append(off)
            return ret_box[0]
        return _fn

    for off in range(0, 0x100, 4):
        engine.w32(table + off, make_slot_stub(engine, make_handler(off)))
    engine.w32(DRIVER_TABLE, table)

    failures = []
    for idx, ret_val in enumerate(cases):
        log.clear()
        ret_box[0] = ret_val
        got_ret = engine.call(FUNC, limit=LIMIT) & 0xFFFFFFFF
        want_ret, want_log = model(ret_val, mutant=mutant)
        if (got_ret, log) != (want_ret, want_log):
            failures.append((idx, (got_ret, list(log)), (want_ret, want_log)))
    return failures


def main():
    parser = argparse.ArgumentParser(description="Verify FUN_004f5d50 (renderer_flush_caches)")
    parser.add_argument("--exe", required=True, help="Path to stock 1.14d game.exe")
    parser.add_argument("--count", type=int, default=64, help="Number of random cases")
    parser.add_argument("--seed", type=int, default=1, help="PRNG seed")
    parser.add_argument("--mutation-check", action="store_true", help="Verify model mutants fail")
    args = parser.parse_args()

    check_sha256(args.exe)
    engine = emu.Emu(args.exe)
    rng = random.Random(args.seed)
    fixed = fixed_cases()
    rand = [rng.getrandbits(32) for _ in range(args.count)]
    cases = fixed + rand

    failures = run_suite(engine, cases)
    if failures:
        print(f"FAIL renderer_flush_caches: {len(failures)}/{len(cases)} mismatches, first={failures[0]}")
        return 1

    if args.mutation_check:
        for mutant in MUTANTS:
            mfail = run_suite(engine, fixed, mutant=mutant)
            if not mfail:
                print(f"FAIL renderer_flush_caches: mutant {mutant} escaped fixed cases")
                return 1

    print(f"PASS renderer_flush_caches: {len(cases)} cases ({len(fixed)} fixed + {len(rand)} random)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
