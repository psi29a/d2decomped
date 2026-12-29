# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_004f65c0 (renderer_world_begin) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python renderer_world_begin.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_004f65c0

FUN_004f65c0 (22 bytes, 0x004f65c0..0x004f65d5) copies DAT_0072db40 into
DAT_0072db44, then tail-jumps to driver vtable slot +0x54 (from DAT_007c8cc0)
with ECX holding DAT_0072db40 and returns the slot's EAX.

Hooked, not claimed: synthetic driver vtable slot +0x54. Checks game.exe only;
d2d is not compared.
"""
import argparse
import hashlib
import random
import sys
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x004F65C0
SRC_GLOBAL = 0x0072DB40
DST_GLOBAL = 0x0072DB44
DRIVER_TABLE = 0x007C8CC0
SLOT_OFF = 0x54
LIMIT = 10000

MUTANTS = ("wrong_slot", "skip_copy", "copy_after_call", "wrong_ret")


def check_sha256(exe_path):
    digest = hashlib.sha256(Path(exe_path).read_bytes()).hexdigest()
    if digest != GAME_SHA256:
        sys.exit(f"unexpected game.exe sha256: {digest}")


def make_slot_stub(engine, handler, nstack=0):
    addr = emu.STUB + 16 * (len(engine.slots) + 1)
    engine.slots[addr] = (f"slot_{addr:x}", lambda m: (handler(m), nstack))
    return addr


def model(src_val, dst_init, ret_val, mutant=None):
    src = src_val & 0xFFFFFFFF
    dst_seen = dst_init & 0xFFFFFFFF if mutant in ("skip_copy", "copy_after_call") else src
    dst_after = dst_init & 0xFFFFFFFF if mutant == "skip_copy" else src
    slot = SLOT_OFF + 4 if mutant == "wrong_slot" else SLOT_OFF
    ret = (ret_val ^ 1) & 0xFFFFFFFF if mutant == "wrong_ret" else ret_val & 0xFFFFFFFF
    return ret, dst_after, [(slot, src, dst_seen)]


def fixed_cases():
    return [
        (0, 0x11111111, 0),
        (1, 0, 1),
        (0xDEADBEEF, 0xCAFEBABE, 0x12345678),
        (0x80000000, 0x7FFFFFFF, 0xFFFFFFFF),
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
                machine.r32(DST_GLOBAL),
            ))
            return ret_box[0]
        return _fn

    for off in range(0, 0x100, 4):
        engine.w32(table + off, make_slot_stub(engine, make_handler(off)))
    engine.w32(DRIVER_TABLE, table)

    failures = []
    for idx, (src_val, dst_init, ret_val) in enumerate(cases):
        log.clear()
        ret_box[0] = ret_val
        engine.w32(SRC_GLOBAL, src_val)
        engine.w32(DST_GLOBAL, dst_init)
        got_ret = engine.call(FUNC, limit=LIMIT) & 0xFFFFFFFF
        got = (got_ret, engine.r32(DST_GLOBAL), list(log))
        want = model(src_val, dst_init, ret_val, mutant=mutant)
        if got != want:
            failures.append((idx, got, want))
    return failures


def main():
    parser = argparse.ArgumentParser(description="Verify FUN_004f65c0 (renderer_world_begin)")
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
        print(f"FAIL renderer_world_begin: {len(failures)}/{len(cases)} mismatches, first={failures[0]}")
        return 1

    if args.mutation_check:
        for mutant in MUTANTS:
            mfail = run_suite(engine, fixed, mutant=mutant)
            if not mfail:
                print(f"FAIL renderer_world_begin: mutant {mutant} escaped fixed cases")
                return 1

    print(f"PASS renderer_world_begin: {len(cases)} cases ({len(fixed)} fixed + {len(rand)} random)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
