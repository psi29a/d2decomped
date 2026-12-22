#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_00464d90: scan both 128-bucket client unit tables for an item via FUN_00464d20.

    cd tools/emu && .venv/bin/python client_units_has_item.py \
        --exe /path/to/game.exe --mutation-check

Disassembly (0x00464d90..0x00464e11, 130 bytes, custom EAX + RET 4, 1 callee):
- Inputs: EAX = item pointer, [EBP+8] = excluded unit pointer.
- Walks all 128 hash buckets at 0x7a5e70, then all 128 hash buckets at 0x7a6070.
  In each bucket, traverses unit chains via [unit+0xe4] and calls
  FUN_00464d20(EAX=unit, EDI=item, stack0=excluded) (RET 4).
- Returns 1 immediately on the first non-zero result from FUN_00464d20, or 0
  if both tables are exhausted with zero results.

# gaps-runs: 00464d90
"""

import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import (
    UC_X86_REG_EAX,
    UC_X86_REG_EBP,
    UC_X86_REG_EBX,
    UC_X86_REG_EDI,
    UC_X86_REG_EIP,
    UC_X86_REG_ESI,
    UC_X86_REG_ESP,
)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x00464D90
CALLEE = 0x00464D20
TABLE_0 = 0x007A5E70
TABLE_1 = 0x007A6070
BUCKETS = 0x80
CALL_LIMIT = 100000

CLAIMS = (
    "skip_second_table",
    "stop_at_bucket_127",
    "skip_chain_next",
    "no_short_circuit",
    "invert_return",
    "wrong_item_reg",
)


class CaseFailure(Exception):
    pass


def simulate(entries, match_unit, item_ptr, excl_ptr, claim=None):
    calls = []
    found = False
    tables = (0,) if claim == "skip_second_table" else (0, 1)
    max_b = 127 if claim == "stop_at_bucket_127" else 128
    by_tb = {}
    for tbl, bucket, units in entries:
        by_tb[(tbl, bucket)] = units
    for tbl in tables:
        for b in range(max_b):
            chain = by_tb.get((tbl, b), [])
            if claim == "skip_chain_next":
                chain = chain[:1]
            for u in chain:
                edi_v = (item_ptr ^ 4) if claim == "wrong_item_reg" else item_ptr
                calls.append((u, edi_v, excl_ptr))
                if u == match_unit:
                    found = True
                    if claim != "no_short_circuit":
                        ret = 0 if claim == "invert_return" else 1
                        return ret, calls
    ret = (0 if found else 1) if claim == "invert_return" else (1 if found else 0)
    return ret, calls


def fixed_cases():
    return [
        ([], None, 0x20010000, 0x20020000),
        ([(0, 0, [0, 1]), (1, 5, [2])], 0, 0x20010004, 0x20020004),
        ([(0, 0, [0, 1]), (0, 127, [2])], 2, 0x20010008, 0x20020008),
        ([(0, 3, [0, 1]), (1, 127, [2])], 1, 0x2001000C, 0x2002000C),
        ([(0, 10, [0]), (1, 64, [1, 2])], 2, 0x20010010, 0x20020010),
        ([(0, 1, [0]), (1, 2, [1])], None, 0x20010014, 0x20020014),
    ]


def build_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    while len(cases) < count:
        idx = 0
        used = set()
        entries = []
        for _ in range(rng.randint(0, 4)):
            tbl = rng.randint(0, 1)
            b = rng.choice([0, 1, 63, 126, 127, rng.randrange(0, 128)])
            if (tbl, b) in used:
                continue
            used.add((tbl, b))
            n = rng.randint(1, 3)
            chain = list(range(idx, idx + n))
            idx += n
            entries.append((tbl, b, chain))
        match_idx = rng.choice([None, *range(idx)]) if idx else None
        item_ptr = rng.randrange(0x1000, 0x7FFF0000)
        excl_ptr = rng.randrange(0x1000, 0x7FFF0000)
        cases.append((entries, match_idx, item_ptr, excl_ptr))
    return cases


def verify(machine, state, unit_pool, case, claim=None):
    entries, match_idx, item_ptr, excl_ptr = case
    mu = machine.mu
    mu.mem_write(TABLE_0, bytes(BUCKETS * 4))
    mu.mem_write(TABLE_1, bytes(BUCKETS * 4))
    mapped = []
    for tbl, b, chain in entries:
        ptrs = [unit_pool[i] for i in chain]
        base = TABLE_0 if tbl == 0 else TABLE_1
        machine.w32(base + b * 4, ptrs[0])
        for j, p in enumerate(ptrs):
            machine.view("unit", p).player_next = ptrs[j + 1] if j + 1 < len(ptrs) else 0
        mapped.append((tbl, b, ptrs))
    match_unit = unit_pool[match_idx] if match_idx is not None else None

    state["calls"].clear()
    state["match"] = match_unit
    saved = {r: mu.reg_read(r) for r in (UC_X86_REG_EBX, UC_X86_REG_ESI, UC_X86_REG_EDI, UC_X86_REG_EBP)}
    esp0 = emu.STACK + emu.STACK_SIZE - 0x1000

    eax = machine.call(FUNC, excl_ptr, regs={"eax": item_ptr}, limit=CALL_LIMIT)

    want_ret, want_calls = simulate(mapped, match_unit, item_ptr, excl_ptr, claim)
    diffs = []
    if eax != want_ret:
        diffs.append(f"eax={eax:#x} want {want_ret:#x}")
    if state["calls"] != want_calls:
        diffs.append(f"calls={state['calls']} want {want_calls}")
    for r, v in saved.items():
        if mu.reg_read(r) != v:
            diffs.append(f"clobbered reg {r}")
    if mu.reg_read(UC_X86_REG_ESP) != esp0:
        diffs.append(f"ESP={mu.reg_read(UC_X86_REG_ESP):#x} want {esp0:#x}")
    if mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        diffs.append(f"EIP={mu.reg_read(UC_X86_REG_EIP):#x}")
    if diffs:
        raise CaseFailure("; ".join(diffs))


def run_suite(machine, state, unit_pool, cases, claim=None):
    for case in cases:
        verify(machine, state, unit_pool, case, claim)


def main():
    ap = argparse.ArgumentParser(description="Oracle for FUN_00464d90 (client_units_has_item)")
    ap.add_argument("--exe", required=True, help="path to stock 1.14d Game.exe")
    ap.add_argument("--count", type=int, default=35, help="minimum total cases to run")
    ap.add_argument("--seed", type=int, default=20261222, help="PRNG seed")
    ap.add_argument("--mutation-check", action="store_true", help="verify planted model bugs fail")
    args = ap.parse_args()

    digest = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    if digest != GAME_SHA256:
        raise SystemExit(f"unexpected exe sha256: {digest}")

    machine = emu.Emu(args.exe)
    state = {"calls": [], "match": None}

    def on_callee(e):
        u = e.mu.reg_read(UC_X86_REG_EAX)
        state["calls"].append((u, e.mu.reg_read(UC_X86_REG_EDI), e.arg(0)))
        return 1 if u == state["match"] else 0

    machine.hook(CALLEE, on_callee, 1)
    unit_pool = [machine.alloc(0x100) for _ in range(16)]
    cases = build_cases(args.count, args.seed)
    run_suite(machine, state, unit_pool, cases)
    print(f"FUN_00464d90 (client_units_has_item): {len(cases)} cases ok")

    if args.mutation_check:
        escaped = []
        for claim in CLAIMS:
            try:
                run_suite(machine, state, unit_pool, cases, claim=claim)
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
