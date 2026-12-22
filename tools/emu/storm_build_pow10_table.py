#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_004142a0: Storm 20x10 negative power-of-10 double table builder.

    cd tools/emu && .venv/bin/python storm_build_pow10_table.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 004142a0
"""

import argparse
import hashlib
import math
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
FUNC = 0x004142A0
TABLE_BASE = 0x007788E0
OUTER_COUNT = 20
INNER_COUNT = 10
TOTAL_ENTRIES = OUTER_COUNT * INNER_COUNT
CALL_LIMIT = 500000

CLAIMS = (
    "wrong_outer_count",
    "wrong_inner_count",
    "multiply_instead_of_div",
    "skip_digit_mul",
    "start_at_zero_exp",
    "poison_last_entry",
)


class CaseFailure(Exception):
    pass


def simulate_table(claim=None):
    out = [float("nan")] * TOTAL_ENTRIES
    outer = 19 if claim == "wrong_outer_count" else OUTER_COUNT
    inner = 9 if claim == "wrong_inner_count" else INNER_COUNT
    idx = 0
    for k in range(1, outer + 1):
        exp = k - 1 if claim == "start_at_zero_exp" else k
        p10 = 10.0 ** exp
        scale = p10 if claim == "multiply_instead_of_div" else (1.0 / p10)
        for d in range(inner):
            val = scale if claim == "skip_digit_mul" else (scale * d)
            if idx < TOTAL_ENTRIES:
                out[idx] = val
            idx += 1
    if claim == "poison_last_entry":
        out[-1] = 0.0
    return out


def verify(machine, fill_byte, claim=None):
    mu = machine.mu
    mu.mem_write(TABLE_BASE, bytes([fill_byte]) * (TOTAL_ENTRIES * 8))

    saved = {r: mu.reg_read(r) for r in (UC_X86_REG_EBX, UC_X86_REG_ESI, UC_X86_REG_EDI, UC_X86_REG_EBP)}
    esp0 = emu.STACK + emu.STACK_SIZE - 0x1000

    machine.call(FUNC, limit=CALL_LIMIT)

    raw = machine.read(TABLE_BASE, TOTAL_ENTRIES * 8)
    got = struct.unpack(f"<{TOTAL_ENTRIES}d", raw)
    want = simulate_table(claim)
    diffs = []
    for i, (g, w) in enumerate(zip(got, want, strict=True)):
        if math.isnan(w) or math.isnan(g) or not math.isclose(g, w, rel_tol=1e-14, abs_tol=0.0):
            diffs.append(f"[{i}] got={g!r} want={w!r}")
            break
    for r, v in saved.items():
        if mu.reg_read(r) != v:
            diffs.append(f"clobbered reg {r}")
    if mu.reg_read(UC_X86_REG_ESP) != esp0:
        diffs.append(f"ESP={mu.reg_read(UC_X86_REG_ESP):#x} want {esp0:#x}")
    if mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        diffs.append(f"EIP={mu.reg_read(UC_X86_REG_EIP):#x}")
    if diffs:
        raise CaseFailure("; ".join(diffs))


def run_suite(machine, fills, claim=None):
    for fb in fills:
        verify(machine, fb, claim)


def main():
    ap = argparse.ArgumentParser(description="Oracle for FUN_004142a0 (storm_build_pow10_table)")
    ap.add_argument("--exe", required=True, help="path to stock 1.14d Game.exe")
    ap.add_argument("--count", type=int, default=4, help="minimum total cases to run")
    ap.add_argument("--seed", type=int, default=20261222, help="PRNG seed")
    ap.add_argument("--mutation-check", action="store_true", help="verify planted model bugs fail")
    args = ap.parse_args()

    digest = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    if digest != GAME_SHA256:
        raise SystemExit(f"unexpected exe sha256: {digest}")

    machine = emu.Emu(args.exe)
    n = max(args.count, 1)
    fills = [(0x55 + i * 17) & 0xFF for i in range(n)]
    run_suite(machine, fills)
    print(f"FUN_004142a0 (storm_build_pow10_table): {len(fills)} cases ok")

    if args.mutation_check:
        escaped = []
        for claim in CLAIMS:
            try:
                run_suite(machine, fills, claim=claim)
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
