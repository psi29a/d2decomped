#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_00416320: Query MPQ archive member file size under Storm critical section.

    cd tools/emu && .venv/bin/python sfile_get_archive_block_size.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 00416320
"""

import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_ECX

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x00416320
CS_ADDR = 0x00779068
IAT_ENTER_CS = 0x006CC218
IAT_LEAVE_CS = 0x006CC214
FN_LOOKUP = 0x00415950
CALL_LIMIT = 20000

CLAIMS = (
    "dont_zero_out_high",
    "skip_enter_cs",
    "skip_leave_cs",
    "ignore_lookup_failure",
    "wrong_sentinel_check",
    "wrong_block_field_offset",
)


def fixed_cases():
    return [
        (False, 0, 0x10, 1, 0xFFFFFFFF, 0x1111, 0x2222),
        (True, 0xDEAD, 0x10, 0, 0xFFFFFFFF, 0x1111, 0x2222),
        (True, 0xDEAD, 0x10, 1, 0, 0x1111, 0x2222),
        (True, 0xDEAD, 0x10, 1, 0xFFFFFFFF, 0x1111, 0x2222),
        (True, 0xBEEF, 0x20, 1, 0xFFFFFFFE, 0x3333, 0x4444),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    return [
        (
            rng.random() < 0.75,
            rng.getrandbits(32),
            rng.getrandbits(32),
            rng.choice((0, 1, 1)),
            rng.choice((0xFFFFFFFF, 0xFFFFFFFF, 0, 1, 0xFFFFFFFE)),
            rng.getrandbits(32),
            rng.getrandbits(32),
        )
        for _ in range(count)
    ]


def model(has_out, init_out, handle, lookup_ok, field_110, blk_0, blk_4, defect=None):
    out_val = (init_out if defect == "dont_zero_out_high" else 0) if has_out else None
    locks = []
    if defect != "skip_enter_cs":
        locks.append(("enter", CS_ADDR))
    locks.append(("lookup", handle))
    if defect != "skip_leave_cs":
        locks.append(("leave", CS_ADDR))
    ok = True if defect == "ignore_lookup_failure" else (lookup_ok != 0)
    sentinel = 0 if defect == "wrong_sentinel_check" else 0xFFFFFFFF
    if ok and field_110 == sentinel:
        res = blk_0 if defect == "wrong_block_field_offset" else blk_4
    else:
        res = 0
    return (res, out_val, tuple(locks))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x416320)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    out_buf = machine.alloc(0x10)
    entry = machine.alloc(0x140)
    block = machine.alloc(0x20)
    entry_view = machine.view("sfile_record", entry)
    block_view = machine.view("sfile_block", block)
    locks = []
    cur_ok = [0]

    def h_enter(e):
        locks.append(("enter", e.arg(0)))
        return 0, 1

    def h_leave(e):
        locks.append(("leave", e.arg(0)))
        return 0, 1

    def h_lookup(e):
        h = e.mu.reg_read(UC_X86_REG_ECX)
        slot = e.mu.reg_read(UC_X86_REG_EAX)
        locks.append(("lookup", h))
        e.w32(slot, entry)
        return cur_ok[0]

    machine.slots[machine.r32(IAT_ENTER_CS)] = ("EnterCriticalSection", h_enter)
    machine.slots[machine.r32(IAT_LEAVE_CS)] = ("LeaveCriticalSection", h_leave)
    machine.hook(FN_LOOKUP, h_lookup, 0)

    cases = fixed_cases() + gen_cases(args.count, args.seed)
    actuals = []
    for has_out, init_out, handle, lookup_ok, field_110, blk_0, blk_4 in cases:
        locks.clear()
        cur_ok[0] = lookup_ok
        machine.w32(out_buf, init_out)
        entry_view.handle = field_110
        entry_view.block = block
        block_view.offset = blk_0
        block_view.size = blk_4
        eax = machine.call(FUNC, handle, out_buf if has_out else 0, limit=CALL_LIMIT)
        actuals.append((eax & 0xFFFFFFFF, machine.r32(out_buf) if has_out else None, tuple(locks)))

    for idx, (c, act) in enumerate(zip(cases, actuals, strict=True)):
        exp = model(*c)
        assert act == exp, f"case {idx} mismatch: actual={act} expected={exp}"

    print(f"OK: {len(cases)} cases")
    if args.mutation_check:
        for defect in CLAIMS:
            caught = any(
                act != model(*c, defect=defect)
                for c, act in zip(cases, actuals, strict=True)
            )
            assert caught, f"mutation not caught: {defect}"
        print(f"MUTATION-CHECK OK: {len(CLAIMS)}/{len(CLAIMS)} caught")


if __name__ == "__main__":
    main()
