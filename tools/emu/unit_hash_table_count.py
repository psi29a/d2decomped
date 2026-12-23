#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_0052dbc0: Count total units across 128 hash buckets at EBX via unit_hash_next.

    cd tools/emu && .venv/bin/python unit_hash_table_count.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 0052dbc0
"""

import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x0052DBC0
UNIT_HASH_NEXT = 0x00552DB0
NUM_BUCKETS = 128
CALL_LIMIT = 50000

CLAIMS = (
    "stop_at_127",
    "skip_bucket_0",
    "count_only_heads",
    "off_by_one_init",
    "skip_head_count",
    "double_count_heads",
)


def model(chains, defect=None):
    start = 1 if defect == "skip_bucket_0" else 0
    end = 127 if defect == "stop_at_127" else NUM_BUCKETS
    total = 1 if defect == "off_by_one_init" else 0
    for idx in range(start, end):
        ch = chains[idx]
        if not ch:
            continue
        if defect == "count_only_heads":
            total += 1
        elif defect == "skip_head_count":
            total += len(ch) - 1
        elif defect == "double_count_heads":
            total += len(ch) + 1
        else:
            total += len(ch)
    return total


def fixed_cases():
    empty = [() for _ in range(NUM_BUCKETS)]
    edges = [() for _ in range(NUM_BUCKETS)]
    edges[0] = (0x1001, 0x1002, 0x1003)
    edges[127] = (0x2001, 0x2002)
    single = [() for _ in range(NUM_BUCKETS)]
    single[64] = (0x3001,)
    return [empty, edges, single]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    next_id = 0x10000
    for _ in range(count):
        buckets = []
        for _ in range(NUM_BUCKETS):
            if rng.random() < 0.15:
                n = rng.randint(1, 4)
                ch = tuple(next_id + k * 4 for k in range(n))
                next_id += n * 4
                buckets.append(ch)
            else:
                buckets.append(())
        cases.append(buckets)
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x52DBC0)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    table = machine.alloc(NUM_BUCKETS * 4)
    next_map = {}

    def h_next(e):
        cur = e.mu.reg_read(UC_X86_REG_ECX) & 0xFFFFFFFF
        return next_map.get(cur, 0)

    machine.hook(UNIT_HASH_NEXT, h_next, 0)

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for chains in cases:
        next_map.clear()
        for i, ch in enumerate(chains):
            machine.w32(table + i * 4, ch[0] if ch else 0)
            for a, b in zip(ch, ch[1:]):
                next_map[a] = b
            if ch:
                next_map[ch[-1]] = 0
        eax = machine.call(FUNC, regs={"ebx": table}, limit=CALL_LIMIT)
        actuals.append(eax & 0xFFFFFFFF)

    for idx, (c, act) in enumerate(zip(cases, actuals, strict=True)):
        exp = model(c)
        assert act == exp, f"case {idx} mismatch: actual={act} expected={exp}"

    if args.mutation_check:
        for defect in CLAIMS:
            caught = any(
                act != model(c, defect=defect)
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
