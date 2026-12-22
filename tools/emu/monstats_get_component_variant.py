#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_00664930: MonStats2 component variant lookup.

    cd tools/emu && .venv/bin/python monstats_get_component_variant.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 00664930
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
FUNC = 0x00664930
TABLES_PTR = 0x00744304
GET_TOKEN = 0x006117D0
CALL_LIMIT = 50000

MON_COUNT = 6
MS2_COUNT = 4

CLAIMS = (
    "allow_comp_16",
    "allow_variant_eq_count",
    "wrong_stride_12",
    "wrong_code_offset",
    "wrong_monstats_stride",
    "ignore_callee_ret",
)


class CaseFailure(Exception):
    pass


def simulate(case, mon_to_ms2, ms2_rows, claim=None):
    mon_id, comp_idx, var_idx = case
    comp_limit = 0x11 if claim == "allow_comp_16" else 0x10
    if not (0 <= (comp_idx & 0xFFFFFFFF) < comp_limit):
        return 0, []
    if mon_id < 0 or mon_id >= MON_COUNT:
        return 0, []
    ms2_id = mon_to_ms2[(mon_id + 1) % MON_COUNT] if claim == "wrong_monstats_stride" else mon_to_ms2[mon_id]
    if ms2_id < 0 or ms2_id >= MS2_COUNT:
        return 0, []
    row = ms2_rows[ms2_id]
    cnt = row[0x15 + comp_idx]
    cond = (cnt >= (var_idx & 0xFFFFFFFF)) if claim == "allow_variant_eq_count" else (cnt > (var_idx & 0xFFFFFFFF))
    if not cond:
        return 0, []
    stride = 10 if claim == "wrong_stride_12" else 12
    off = 0x25 if claim == "wrong_code_offset" else 0x26
    code = row[(off + comp_idx * stride + var_idx) % 0x134]
    ret = code if claim == "ignore_callee_ret" else (0x700000 + code * 4)
    return ret, [("token", code)]


def fixed_cases():
    # (mon_id, comp_idx, var_idx)
    return [
        (0, 0, 0),
        (1, 3, 2),
        (2, 15, 1),
        (0, 16, 0),
        (1, 3, 4),
        (-1, 0, 0),
        (3, 1, 0),
    ]


def build_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    while len(cases) < count:
        cases.append((
            rng.randint(-1, MON_COUNT + 1),
            rng.randint(0, 18),
            rng.randint(0, 10),
        ))
    return cases


def verify(machine, state, mon_to_ms2, ms2_rows, case, claim=None):
    mon_id, comp_idx, var_idx = case
    mu = machine.mu
    state["events"].clear()

    saved = {r: mu.reg_read(r) for r in (UC_X86_REG_EBX, UC_X86_REG_ESI, UC_X86_REG_EDI, UC_X86_REG_EBP)}
    esp0 = emu.STACK + emu.STACK_SIZE - 0x1000

    ret = machine.call(FUNC, mon_id & 0xFFFFFFFF, comp_idx & 0xFFFFFFFF, var_idx & 0xFFFFFFFF, limit=CALL_LIMIT)

    want_ret, want_events = simulate(case, mon_to_ms2, ms2_rows, claim)
    diffs = []
    if ret != want_ret:
        diffs.append(f"ret={ret:#x} want {want_ret:#x}")
    if state["events"] != want_events:
        diffs.append(f"events={state['events']} want {want_events}")
    for r, v in saved.items():
        if mu.reg_read(r) != v:
            diffs.append(f"clobbered reg {r}")
    if mu.reg_read(UC_X86_REG_ESP) != esp0:
        diffs.append(f"ESP={mu.reg_read(UC_X86_REG_ESP):#x} want {esp0:#x}")
    if mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        diffs.append(f"EIP={mu.reg_read(UC_X86_REG_EIP):#x}")
    if diffs:
        raise CaseFailure("; ".join(diffs))


def run_suite(machine, state, mon_to_ms2, ms2_rows, cases, claim=None):
    for case in cases:
        verify(machine, state, mon_to_ms2, ms2_rows, case, claim)


def main():
    ap = argparse.ArgumentParser(description="Oracle for FUN_00664930 (monstats_get_component_variant)")
    ap.add_argument("--exe", required=True, help="path to stock 1.14d Game.exe")
    ap.add_argument("--count", type=int, default=40, help="minimum total cases to run")
    ap.add_argument("--seed", type=int, default=20261222, help="PRNG seed")
    ap.add_argument("--mutation-check", action="store_true", help="verify planted model bugs fail")
    args = ap.parse_args()

    digest = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    if digest != GAME_SHA256:
        raise SystemExit(f"unexpected exe sha256: {digest}")

    machine = emu.Emu(args.exe)
    mu = machine.mu
    tables = machine.alloc(0xB00)
    monstats = machine.alloc(MON_COUNT * 0x1A8)
    ms2_base = machine.alloc(MS2_COUNT * 0x134)

    mon_to_ms2 = [0, 1, 2, -1, 3, 99]
    for i, m2 in enumerate(mon_to_ms2):
        mu.mem_write(monstats + i * 0x1A8 + 0x18, struct.pack("<h", m2))

    rng = random.Random(0x664930)
    ms2_rows = []
    for i in range(MS2_COUNT):
        row = bytearray(0x134)
        row[0x15 + 16] = 5
        for c in range(16):
            row[0x15 + c] = 4 if (i == 1 and c == 3) else rng.randint(2, 8)
            for v in range(12):
                off = 0x26 + c * 12 + v
                if off < 0x134:
                    row[off] = rng.randint(1, 250)
        mu.mem_write(ms2_base + i * 0x134, bytes(row))
        ms2_rows.append(bytes(row))

    mu.mem_write(TABLES_PTR, struct.pack("<I", tables))
    mu.mem_write(tables + 0xA78, struct.pack("<I", monstats))
    mu.mem_write(tables + 0xA80, struct.pack("<I", MON_COUNT))
    mu.mem_write(tables + 0xA90, struct.pack("<I", ms2_base))
    mu.mem_write(tables + 0xA98, struct.pack("<I", MS2_COUNT))

    state = {"events": []}

    def on_token(e):
        code = e.arg(0)
        state["events"].append(("token", code))
        return 0x700000 + code * 4

    machine.hook(GET_TOKEN, on_token, 1)
    cases = build_cases(args.count, args.seed)
    run_suite(machine, state, mon_to_ms2, ms2_rows, cases)
    print(f"FUN_00664930 (monstats_get_component_variant): {len(cases)} cases ok")

    if args.mutation_check:
        escaped = []
        for claim in CLAIMS:
            try:
                run_suite(machine, state, mon_to_ms2, ms2_rows, cases, claim=claim)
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
