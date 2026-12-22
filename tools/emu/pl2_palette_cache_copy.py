#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_004f8e40: PL2 palette descriptor and 49x256B table cache copier.

    cd tools/emu && .venv/bin/python pl2_palette_cache_copy.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 004f8e40
"""

import argparse
import hashlib
import random
import struct
from pathlib import Path

from unicorn.x86_const import (
    UC_X86_REG_EBP,
    UC_X86_REG_EBX,
    UC_X86_REG_EDI,
    UC_X86_REG_EIP,
    UC_X86_REG_ESI,
    UC_X86_REG_ESP,
)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x004F8E40
DESC_DST = 0x007D5458
DESC_PTR = 0x007D5578
TABLES_DST = 0x007D2348
NUM_TABLES = 49
CALL_LIMIT = 50000

CLAIMS = (
    "wrong_header_count",
    "wrong_cache_ptr",
    "wrong_table_count",
    "wrong_table_stride",
    "wrong_ptr_start",
    "skip_table_copy",
)


class CaseFailure(Exception):
    pass


def verify(machine, ptrs, seed, claim=None):
    src_desc, src_tables = ptrs
    rng = random.Random(seed)
    mu = machine.mu

    # Prepare 49 source 256B tables
    tables = [bytes(rng.randrange(0, 256) for _ in range(256)) for _ in range(NUM_TABLES)]
    for i, t in enumerate(tables):
        mu.mem_write(src_tables + i * 256, t)

    # Prepare 0x48-dword descriptor; slots 3..51 (+0x0c..+0xcc) hold the 49 pointers
    desc_dwords = [rng.randrange(0, 0x100000000) for _ in range(0x48)]
    for i in range(NUM_TABLES):
        desc_dwords[3 + i] = src_tables + i * 256
    desc_bytes = struct.pack("<72I", *desc_dwords)
    mu.mem_write(src_desc, desc_bytes)

    # Poison destination regions
    mu.mem_write(DESC_DST, b"\xAA" * 0x120)
    machine.w32(DESC_PTR, 0xDEADBEEF)
    mu.mem_write(TABLES_DST, b"\x55" * (NUM_TABLES * 256))

    saved = {r: mu.reg_read(r) for r in (UC_X86_REG_EBX, UC_X86_REG_ESI, UC_X86_REG_EDI, UC_X86_REG_EBP)}
    esp0 = emu.STACK + emu.STACK_SIZE - 0x1000

    machine.call(FUNC, ecx=src_desc, limit=CALL_LIMIT)

    # Build expected outputs under optional claim
    want_desc = bytearray(desc_bytes)
    if claim == "wrong_header_count":
        want_desc[-4:] = b"\xAA\xAA\xAA\xAA"
    want_ptr = src_desc if claim == "wrong_cache_ptr" else DESC_DST
    want_tables = bytearray(b"\x55" * (NUM_TABLES * 256))
    if claim != "skip_table_copy":
        cnt = NUM_TABLES - 1 if claim == "wrong_table_count" else NUM_TABLES
        start = 1 if claim == "wrong_ptr_start" else 0
        stride = 128 if claim == "wrong_table_stride" else 256
        for i in range(cnt):
            if start + i < NUM_TABLES and i * stride + 256 <= len(want_tables):
                want_tables[i * stride : i * stride + 256] = tables[start + i]

    got_desc = machine.read(DESC_DST, 0x120)
    got_ptr = machine.r32(DESC_PTR)
    got_tables = machine.read(TABLES_DST, NUM_TABLES * 256)

    diffs = []
    if got_desc != bytes(want_desc):
        diffs.append("desc mismatch")
    if got_ptr != want_ptr:
        diffs.append(f"ptr={got_ptr:#x} want {want_ptr:#x}")
    if got_tables != bytes(want_tables):
        diffs.append("tables mismatch")
    for r, v in saved.items():
        if mu.reg_read(r) != v:
            diffs.append(f"clobbered reg {r}")
    if mu.reg_read(UC_X86_REG_ESP) != esp0:
        diffs.append(f"ESP={mu.reg_read(UC_X86_REG_ESP):#x} want {esp0:#x}")
    if mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        diffs.append(f"EIP={mu.reg_read(UC_X86_REG_EIP):#x}")
    if diffs:
        raise CaseFailure("; ".join(diffs))


def run_suite(machine, ptrs, seeds, claim=None):
    for s in seeds:
        verify(machine, ptrs, s, claim)


def main():
    ap = argparse.ArgumentParser(description="Oracle for FUN_004f8e40 (pl2_palette_cache_copy)")
    ap.add_argument("--exe", required=True, help="path to stock 1.14d Game.exe")
    ap.add_argument("--count", type=int, default=40, help="minimum total cases to run")
    ap.add_argument("--seed", type=int, default=20261222, help="PRNG seed")
    ap.add_argument("--mutation-check", action="store_true", help="verify planted model bugs fail")
    args = ap.parse_args()

    digest = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    if digest != GAME_SHA256:
        raise SystemExit(f"unexpected exe sha256: {digest}")

    machine = emu.Emu(args.exe)
    ptrs = (machine.alloc(0x200), machine.alloc(NUM_TABLES * 256))
    n = max(args.count, 3)
    seeds = [args.seed + i for i in range(n)]
    run_suite(machine, ptrs, seeds)
    print(f"FUN_004f8e40 (pl2_palette_cache_copy): {len(seeds)} cases ok")

    if args.mutation_check:
        escaped = []
        for claim in CLAIMS:
            try:
                run_suite(machine, ptrs, seeds, claim=claim)
            except CaseFailure:
                print(f"  mutation {claim}: caught")
            else:
                print(f"  mutation {claim}: ESCAPED")
                escaped.append(claim)
        if escaped:
            raise SystemExit(f"escaped mutations: {', '.join(escaped)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
