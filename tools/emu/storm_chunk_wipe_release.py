#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_00411c20: Storm chunk optional 0xDD wipe followed by chunk release.

    cd tools/emu && .venv/bin/python storm_chunk_wipe_release.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 00411c20
"""

import argparse
import hashlib
import random
import struct
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EDI

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x00411C20
MEMSET_FN = 0x0041D2C0
RELEASE_FN = 0x00411AA0
WIPE_FLAG_ADDR = 0x007788CC
CALL_LIMIT = 20000

CLAIMS = (
    "ignore_wipe_global",
    "ignore_flag_bit2",
    "ignore_flag_bit0",
    "ignore_pad_byte",
    "wrong_fill_byte",
    "wrong_header_overhead",
)


def model(wipe_global, chunk_size, pad_byte, flags, user_ptr, rel_ret, defect=None):
    do_wipe = (True if defect == "ignore_wipe_global" else (wipe_global != 0)) and (
        True if defect == "ignore_flag_bit2" else ((flags & 4) == 0)
    )
    wipe_call = None
    if do_wipe:
        extra = 0 if defect == "ignore_flag_bit0" else (2 * (flags & 1))
        pad = 0 if defect == "ignore_pad_byte" else (pad_byte & 0xFF)
        overhead = 4 if defect == "wrong_header_overhead" else 8
        length = ((chunk_size & 0xFFFF) - extra - pad - overhead) & 0xFFFFFFFF
        fill = 0x00 if defect == "wrong_fill_byte" else 0xDD
        wipe_call = (user_ptr & 0xFFFFFFFF, length, fill)
    return (rel_ret & 0xFFFFFFFF, wipe_call, True)


def fixed_cases():
    return [
        (0, 0x40, 4, 0, 0x500000, 1),
        (1, 0x40, 4, 4, 0x500000, 2),
        (1, 0x100, 6, 1, 0x500100, 0x12345678),
        (1, 0x20, 0, 0, 0x500200, 0),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    for _ in range(count):
        wg = rng.choice([0, 1, rng.getrandbits(32)])
        sz = rng.randint(0x10, 0xFFFF)
        pad = rng.randint(0, 0xFF)
        flags = rng.randint(0, 0xFF)
        uptr = rng.getrandbits(32)
        rret = rng.getrandbits(32)
        cases.append((wg, sz, pad, flags, uptr, rret))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x411C20)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    hdr_buf = machine.alloc(0x10)
    state = {"wipe": None, "released_ok": False, "rel_ret": 0}

    def h_memset(e):
        state["wipe"] = (e.arg(0), e.arg(1), e.arg(2))
        return 0

    def h_release(e):
        state["released_ok"] = (e.mu.reg_read(UC_X86_REG_EDI) == hdr_buf)
        return state["rel_ret"]

    machine.hook(MEMSET_FN, h_memset, 3)
    machine.hook(RELEASE_FN, h_release, 0)

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for wg, sz, pad, flags, uptr, rret in cases:
        machine.w32(WIPE_FLAG_ADDR, wg)
        machine.mu.mem_write(hdr_buf, struct.pack("<HBB", sz & 0xFFFF, pad & 0xFF, flags & 0xFF))
        state["wipe"] = None
        state["released_ok"] = False
        state["rel_ret"] = rret
        eax = machine.call(FUNC, uptr, regs={"eax": hdr_buf}, limit=CALL_LIMIT)
        actuals.append((eax & 0xFFFFFFFF, state["wipe"], state["released_ok"]))

    for idx, (c, act) in enumerate(zip(cases, actuals, strict=True)):
        exp = model(*c)
        assert act == exp, f"case {idx} mismatch: actual={act} expected={exp}"

    if args.mutation_check:
        for defect in CLAIMS:
            caught = any(
                act != model(*c, defect=defect)
                for c, act in zip(cases, actuals, strict=True)
            )
            assert caught, f"mutation not caught: {defect}"

    print(
        f"OK: {len(cases)} cases, {len(CLAIMS)} mutations"
        if args.mutation_check
        else f"OK: {len(cases)} cases"
    )


if __name__ == "__main__":
    main()
