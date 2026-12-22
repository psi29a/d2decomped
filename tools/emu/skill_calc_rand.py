#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_00643700: Skill formula rand(lo, hi) builtin.

    cd tools/emu && .venv/bin/python skill_calc_rand.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 00643700
"""

import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x00643700
SEED_RAND_BELOW = 0x0045C3E0
CALL_LIMIT = 20000

CLAIMS = (
    "skip_null_ctx_guard",
    "unsigned_lo_hi_cmp",
    "off_by_one_span",
    "wrong_seed_offset",
    "skip_add_lo",
    "return_hi_when_lo_ge_hi",
)


def s32(v):
    v &= 0xFFFFFFFF
    return v - 0x100000000 if (v & 0x80000000) else v


def model(has_ctx, lo, hi, rand_ret, seed_base, defect=None):
    if not has_ctx:
        if defect == "skip_null_ctx_guard":
            return (lo & 0xFFFFFFFF, ())
        return (0, ())
    if defect == "unsigned_lo_hi_cmp":
        is_lt = (lo & 0xFFFFFFFF) < (hi & 0xFFFFFFFF)
    else:
        is_lt = s32(lo) < s32(hi)
    if not is_lt:
        ret = (hi & 0xFFFFFFFF) if defect == "return_hi_when_lo_ge_hi" else (lo & 0xFFFFFFFF)
        return (ret, ())
    off = 0x24 if defect == "wrong_seed_offset" else 0x20
    span = ((hi - lo) if defect == "off_by_one_span" else (hi - lo + 1)) & 0xFFFFFFFF
    events = (("rand", (seed_base + off) & 0xFFFFFFFF, span),)
    res = (rand_ret & 0xFFFFFFFF) if defect == "skip_add_lo" else ((rand_ret + lo) & 0xFFFFFFFF)
    return (res, events)


def fixed_cases():
    return [
        (False, 5, 10, 2),
        (True, 10, 10, 3),
        (True, 10, 5, 3),
        (True, 0xFFFFFFFC, 4, 3),
        (True, 5, 12, 4),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    for _ in range(count):
        lo = rng.randint(-1000, 1000) & 0xFFFFFFFF
        hi = rng.randint(-1000, 1000) & 0xFFFFFFFF
        cases.append((rng.choice((False, True, True)), lo, hi, rng.randrange(0, 100)))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x643700)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    ctx = machine.alloc(0x10)
    seed_base = machine.alloc(0x40)
    machine.w32(ctx, seed_base)
    state = {"events": [], "rand_ret": 0}

    def on_rand(e):
        state["events"].append((
            "rand",
            e.mu.reg_read(UC_X86_REG_ECX) & 0xFFFFFFFF,
            e.mu.reg_read(UC_X86_REG_EDX) & 0xFFFFFFFF,
        ))
        return state["rand_ret"]

    machine.hook(SEED_RAND_BELOW, on_rand, 0)

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for has_ctx, lo, hi, rand_ret in cases:
        state["events"].clear()
        state["rand_ret"] = rand_ret & 0xFFFFFFFF
        eax = machine.call(
            FUNC, 0, ctx if has_ctx else 0,
            ecx=lo & 0xFFFFFFFF, edx=hi & 0xFFFFFFFF, limit=CALL_LIMIT,
        )
        actuals.append((eax & 0xFFFFFFFF, tuple(state["events"])))

    for idx, (c, act) in enumerate(zip(cases, actuals, strict=True)):
        exp = model(*c, seed_base)
        assert act == exp, f"case {idx} mismatch: actual={act} expected={exp}"

    if args.mutation_check:
        for defect in CLAIMS:
            caught = any(
                act != model(*c, seed_base, defect=defect)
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
