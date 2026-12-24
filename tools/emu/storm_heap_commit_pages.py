#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_00411bd0: Commit additional VirtualAlloc pages for a Storm heap arena.

    cd tools/emu && .venv/bin/python storm_heap_commit_pages.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 00411bd0
"""

import argparse
import hashlib
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x00411BD0
IAT_VIRTUAL_ALLOC = 0x006CC21C
OFF_GRAN = 0x28
OFF_CUR = 0x2C
OFF_MAX = 0x30
MEM_COMMIT = 0x1000
PAGE_READWRITE = 4
CALL_LIMIT = 20000

CLAIMS = (
    "skip_align_round_up",
    "skip_max_clamp",
    "wrong_alloc_addr",
    "wrong_alloc_flags",
    "update_cur_on_fail",
    "return_va_ptr_instead_of_one",
)


def u32(v):
    return v & 0xFFFFFFFF


def model(heap_ptr, need, gran, cur, max_sz, va_ret, defect=None):
    delta = u32(need - cur)
    if defect != "skip_align_round_up":
        rem = delta & (gran - 1)
        if rem != 0:
            delta = u32(delta + (gran - rem))
    if defect != "skip_max_clamp":
        if u32(cur + delta) > max_sz:
            delta = u32(max_sz - cur)
    addr = heap_ptr if defect == "wrong_alloc_addr" else u32(heap_ptr + cur)
    fl = 0x2000 if defect == "wrong_alloc_flags" else MEM_COMMIT
    va_call = (addr, delta, fl, PAGE_READWRITE)
    if va_ret == 0:
        out_cur = u32(cur + delta) if defect == "update_cur_on_fail" else cur
        return (0, va_call, out_cur)
    out_cur = u32(cur + delta)
    ret = va_ret if defect == "return_va_ptr_instead_of_one" else 1
    return (ret, va_call, out_cur)


def fixed_cases():
    return [
        # unaligned need, below max, succeeds
        (0x1500, 0x1000, 0x1000, 0x10000, 0x500000),
        # aligned need, exceeds max (clamped), succeeds
        (0x12000, 0x1000, 0x4000, 0x10000, 0x600000),
        # VirtualAlloc fails
        (0x3000, 0x1000, 0x1000, 0x10000, 0),
        # already multiple of granularity (rem == 0)
        (0x5000, 0x1000, 0x1000, 0x10000, 0x700000),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    for _ in range(count):
        gran = rng.choice([0x1000, 0x2000, 0x4000, 0x10000])
        max_sz = gran * rng.randint(4, 32)
        cur = gran * rng.randint(1, 3)
        need = rng.randint(cur + 1, max_sz + gran * 2)
        va_ret = 0 if rng.random() < 0.25 else rng.randint(0x10000, 0x7FFFFFFF)
        cases.append((need, gran, cur, max_sz, va_ret))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x411BD0)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    heap_buf = machine.alloc(0x100)
    state = {"va_ret": 0, "call": None}

    def h_va(e):
        state["call"] = (e.arg(0), e.arg(1), e.arg(2), e.arg(3))
        return state["va_ret"], 4

    machine.slots[machine.r32(IAT_VIRTUAL_ALLOC)] = ("VirtualAlloc", h_va)

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for need, gran, cur, max_sz, va_ret in cases:
        state["va_ret"] = va_ret
        state["call"] = None
        machine.w32(heap_buf + OFF_GRAN, gran)
        machine.w32(heap_buf + OFF_CUR, cur)
        machine.w32(heap_buf + OFF_MAX, max_sz)
        eax = machine.call(FUNC, regs={"eax": need, "edi": heap_buf}, limit=CALL_LIMIT)
        actuals.append((eax & 0xFFFFFFFF, state["call"], machine.r32(heap_buf + OFF_CUR)))

    for idx, (c, act) in enumerate(zip(cases, actuals, strict=True)):
        exp = model(heap_buf, *c)
        assert act == exp, f"case {idx} mismatch: actual={act} expected={exp}"

    if args.mutation_check:
        for defect in CLAIMS:
            caught = any(
                act != model(heap_buf, *c, defect=defect)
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
