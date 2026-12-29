# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_004f6430 (renderer_ambient_rgb) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python renderer_ambient_rgb.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_004f6430

FUN_004f6430 (27 bytes, 0x004f6430..0x004f644a, stdcall ret 0xc) dispatches
three arguments (r, g, b) to driver vtable slot +0x78 (from DAT_007c8cc0) as
fastcall (ECX=r, EDX=g, stack[0]=b, ret 4) and returns the slot's EAX.

Hooked, not claimed: synthetic driver vtable slot +0x78. Checks game.exe only;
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
FUNC = 0x004F6430
DRIVER_TABLE = 0x007C8CC0
SLOT_OFF = 0x78
LIMIT = 10000

MUTANTS = ("wrong_slot", "swap_rg", "swap_gb", "wrong_ret")


def check_sha256(exe_path):
    digest = hashlib.sha256(Path(exe_path).read_bytes()).hexdigest()
    if digest != GAME_SHA256:
        sys.exit(f"unexpected game.exe sha256: {digest}")


def make_slot_stub(engine, handler, nstack=0):
    addr = emu.STUB + 16 * (len(engine.slots) + 1)
    engine.slots[addr] = (f"slot_{addr:x}", lambda m: (handler(m), nstack))
    return addr


def model(r_val, g_val, b_val, ret_val, mutant=None):
    r = r_val & 0xFFFFFFFF
    g = g_val & 0xFFFFFFFF
    b = b_val & 0xFFFFFFFF
    slot = SLOT_OFF + 4 if mutant == "wrong_slot" else SLOT_OFF
    if mutant == "swap_rg":
        r, g = g, r
    elif mutant == "swap_gb":
        g, b = b, g
    ret = (ret_val ^ 1) & 0xFFFFFFFF if mutant == "wrong_ret" else ret_val & 0xFFFFFFFF
    return ret, [(slot, r, g, b)]


def fixed_cases():
    return [
        (0, 0, 0, 0),
        (0x10, 0x20, 0x30, 1),
        (0xFF, 0x80, 0x01, 0x12345678),
        (0xDEADBEEF, 0xCAFEBABE, 0x0BADF00D, 0xFFFFFFFF),
    ]


def run_suite(engine, cases, mutant=None):
    log = []
    ret_box = [0]
    table = engine.alloc(0x100)

    def make_handler(off):
        def _fn(machine):
            log.append((
                off,
                machine.mu.reg_read(UC_X86_REG_ECX) & 0xFFFFFFFF,
                machine.mu.reg_read(UC_X86_REG_EDX) & 0xFFFFFFFF,
                machine.arg(0) & 0xFFFFFFFF,
            ))
            return ret_box[0]
        return _fn

    for off in range(0, 0x100, 4):
        engine.w32(table + off, make_slot_stub(engine, make_handler(off), nstack=1))
    engine.w32(DRIVER_TABLE, table)

    failures = []
    for idx, (r_val, g_val, b_val, ret_val) in enumerate(cases):
        log.clear()
        ret_box[0] = ret_val
        got_ret = engine.call(FUNC, r_val, g_val, b_val, limit=LIMIT) & 0xFFFFFFFF
        want_ret, want_log = model(r_val, g_val, b_val, ret_val, mutant=mutant)
        if (got_ret, log) != (want_ret, want_log):
            failures.append((idx, (got_ret, list(log)), (want_ret, want_log)))
    return failures


def main():
    parser = argparse.ArgumentParser(description="Verify FUN_004f6430 (renderer_ambient_rgb)")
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
        print(f"FAIL renderer_ambient_rgb: {len(failures)}/{len(cases)} mismatches, first={failures[0]}")
        return 1

    if args.mutation_check:
        for mutant in MUTANTS:
            mfail = run_suite(engine, fixed, mutant=mutant)
            if not mfail:
                print(f"FAIL renderer_ambient_rgb: mutant {mutant} escaped fixed cases")
                return 1

    print(f"PASS renderer_ambient_rgb: {len(cases)} cases ({len(fixed)} fixed + {len(rand)} random)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
