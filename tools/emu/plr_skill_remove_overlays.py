#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_004d9630: remove both overlay ranges for a skill state from a unit.

    cd tools/emu && .venv/bin/python plr_skill_remove_overlays.py \
        --exe /path/to/game.exe --mutation-check

Disassembly (0x004d9630..0x004d96aa, 123 bytes, fastcall RET, 1 callee):
- Inputs: ECX = unit pointer, EDX = signed state_id.
- Rejects state_id < 0 or state_id >= [[0x744304] + 0xc4].
- Indexes 60-byte row at [[0x744304] + 0xbc] + state_id * 60; returns if null.
- Reads signed i16 bounds (s1=[row+2], e1=[row+4]) and (s2=[row+6], e2=[row+8]).
  For each range with start >= 0 and start <= end, calls
  gfx_overlay_remove_row FUN_0046f0c0(ECX=unit, EDX=0, overlay_id) for every
  inclusive ID from start through end.

# gaps-runs: 004d9630
"""

import argparse
import hashlib
import random
import struct
from pathlib import Path

from unicorn.x86_const import (
    UC_X86_REG_EBP,
    UC_X86_REG_EBX,
    UC_X86_REG_ECX,
    UC_X86_REG_EDI,
    UC_X86_REG_EDX,
    UC_X86_REG_EIP,
    UC_X86_REG_ESI,
    UC_X86_REG_ESP,
)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x004D9630
CALLEE = 0x0046F0C0
TBL_PTR_ADDR = 0x00744304
ROW_STRIDE = 60
CALL_LIMIT = 50000

CLAIMS = (
    "exclusive_upper_bound",
    "skip_second_range",
    "allow_negative_start",
    "off_by_one_max_state",
    "wrong_row_stride",
    "nonzero_edx_arg",
)


class CaseFailure(Exception):
    pass


def simulate(unit, state_id, count, rows, claim=None):
    max_ok = count + 1 if claim == "off_by_one_max_state" else count
    if state_id < 0 or state_id >= max_ok:
        return []
    row_idx = (state_id + 1) if (claim == "wrong_row_stride" and state_id + 1 < len(rows)) else state_id
    s1, e1, s2, e2 = rows[row_idx]
    out = []
    edx_val = 1 if claim == "nonzero_edx_arg" else 0
    end_adj = 0 if claim == "exclusive_upper_bound" else 1
    if claim == "allow_negative_start" or s1 >= 0:
        for ov in range(s1, e1 + end_adj):
            out.append((unit, edx_val, ov & 0xFFFFFFFF))
    if claim != "skip_second_range" and (claim == "allow_negative_start" or s2 >= 0):
        for ov in range(s2, e2 + end_adj):
            out.append((unit, edx_val, ov & 0xFFFFFFFF))
    return out


def fixed_cases():
    rows = [
        (10, 12, 20, 21),
        (-1, 2, 5, 5),
        (8, 6, -2, -1),
        (0, 1, 3, 4),
    ]
    return [
        (0x20010000, 0, 4, rows),
        (0x20010000, 1, 4, rows),
        (0x20010000, 2, 4, rows),
        (0x20010000, 3, 4, rows),
        (0x20010000, -1, 4, rows),
        (0x20010000, 4, 4, rows + [(9, 10, 11, 12)]),
    ]


def build_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    while len(cases) < count:
        n_rows = 5
        rows = []
        for _ in range(n_rows + 1):
            s1 = rng.randint(-2, 15)
            e1 = s1 + rng.randint(-1, 4)
            s2 = rng.randint(-2, 15)
            e2 = s2 + rng.randint(-1, 4)
            rows.append((s1, e1, s2, e2))
        state_id = rng.choice([-2, -1, 0, 1, 2, 3, 4, 5])
        unit = rng.randrange(0x1000, 0x7FFF0000)
        cases.append((unit, state_id, n_rows, rows))
    return cases


def verify(machine, calls, tbl_ptr, rows_ptr, case, claim=None):
    unit, state_id, count, rows = case
    mu = machine.mu
    machine.w32(TBL_PTR_ADDR, tbl_ptr)
    machine.w32(tbl_ptr + 0xBC, rows_ptr)
    machine.w32(tbl_ptr + 0xC4, count)
    for i, (s1, e1, s2, e2) in enumerate(rows):
        mu.mem_write(rows_ptr + i * ROW_STRIDE + 2, struct.pack("<hhhh", s1, e1, s2, e2))
    calls.clear()

    saved = {r: mu.reg_read(r) for r in (UC_X86_REG_EBX, UC_X86_REG_ESI, UC_X86_REG_EDI, UC_X86_REG_EBP)}
    esp0 = emu.STACK + emu.STACK_SIZE - 0x1000

    machine.call(FUNC, ecx=unit, edx=state_id & 0xFFFFFFFF, limit=CALL_LIMIT)

    want = simulate(unit, state_id, count, rows, claim)
    diffs = []
    if calls != want:
        diffs.append(f"calls={calls} want {want}")
    for r, v in saved.items():
        if mu.reg_read(r) != v:
            diffs.append(f"clobbered reg {r}")
    if mu.reg_read(UC_X86_REG_ESP) != esp0:
        diffs.append(f"ESP={mu.reg_read(UC_X86_REG_ESP):#x} want {esp0:#x}")
    if mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        diffs.append(f"EIP={mu.reg_read(UC_X86_REG_EIP):#x}")
    if diffs:
        raise CaseFailure("; ".join(diffs))


def run_suite(machine, calls, tbl_ptr, rows_ptr, cases, claim=None):
    for case in cases:
        verify(machine, calls, tbl_ptr, rows_ptr, case, claim)


def main():
    ap = argparse.ArgumentParser(description="Oracle for FUN_004d9630 (plr_skill_remove_overlays)")
    ap.add_argument("--exe", required=True, help="path to stock 1.14d Game.exe")
    ap.add_argument("--count", type=int, default=40, help="minimum total cases to run")
    ap.add_argument("--seed", type=int, default=20261222, help="PRNG seed")
    ap.add_argument("--mutation-check", action="store_true", help="verify planted model bugs fail")
    args = ap.parse_args()

    digest = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    if digest != GAME_SHA256:
        raise SystemExit(f"unexpected exe sha256: {digest}")

    machine = emu.Emu(args.exe)
    calls = []

    def on_callee(e):
        calls.append((e.mu.reg_read(UC_X86_REG_ECX), e.mu.reg_read(UC_X86_REG_EDX), e.arg(0)))
        return 0

    machine.hook(CALLEE, on_callee, 1)
    tbl_ptr = machine.alloc(0x100)
    rows_ptr = machine.alloc(16 * ROW_STRIDE)
    cases = build_cases(args.count, args.seed)
    run_suite(machine, calls, tbl_ptr, rows_ptr, cases)
    print(f"FUN_004d9630 (plr_skill_remove_overlays): {len(cases)} cases ok")

    if args.mutation_check:
        escaped = []
        for claim in CLAIMS:
            try:
                run_suite(machine, calls, tbl_ptr, rows_ptr, cases, claim=claim)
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
