#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_00528630: Free the two SRP bignums in a context when its initialized flag is nonzero.

    cd tools/emu && .venv/bin/python srp_context_free_numbers.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 00528630
"""

import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x00528630
BIGNUM_FREE = 0x0052A600
CALL_LIMIT = 20000

CLAIMS = (
    "skip_flag_check",
    "never_free",
    "skip_free_8",
    "skip_free_4",
    "swap_free_order",
    "skip_clear_flag",
)


def model(flag, num4, num8, defect=None):
    flag &= 0xFFFFFFFF
    num4 &= 0xFFFFFFFF
    num8 &= 0xFFFFFFFF
    active = True if defect == "skip_flag_check" else (False if defect == "never_free" else flag != 0)
    events = []
    if active:
        e8 = [("free", num8)] if defect != "skip_free_8" else []
        e4 = [("free", num4)] if defect != "skip_free_4" else []
        if defect == "swap_free_order":
            events.extend(e4)
            events.extend(e8)
        else:
            events.extend(e8)
            events.extend(e4)
    flag_after = flag if defect == "skip_clear_flag" else 0
    return (flag_after, tuple(events))


def fixed_cases():
    return [
        (0, 0x11111111, 0x22222222),
        (1, 0x11111111, 0x22222222),
        (2, 0xAAAAAAAA, 0xBBBBBBBB),
        (0xFFFFFFFF, 0x00000004, 0x00000008),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    for _ in range(count):
        cases.append((
            rng.choice((0, 0, 1, rng.randint(1, 0xFFFF))),
            rng.getrandbits(32),
            rng.getrandbits(32),
        ))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x528630)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    holder = machine.alloc(0x10)
    ctx = machine.alloc(0x20)
    machine.w32(holder, ctx)
    events = []

    def on_free(e):
        events.append(("free", e.mu.reg_read(UC_X86_REG_ECX)))
        return 0

    machine.hook(BIGNUM_FREE, on_free, 0)

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for flag, num4, num8 in cases:
        machine.w32(ctx, flag)
        machine.w32(ctx + 4, num4)
        machine.w32(ctx + 8, num8)
        events.clear()
        machine.call(FUNC, ecx=holder, limit=CALL_LIMIT)
        actuals.append((machine.r32(ctx), tuple(events)))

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
