#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_0044dfb0: Return remaining ms in {base, length} tick window, clearing pair on expiry.

    cd tools/emu && .venv/bin/python tick_window_remaining_ms.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 0044dfb0
"""

import argparse
import hashlib
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x0044DFB0
IAT_GET_TICK_COUNT = 0x006CC260
CALL_LIMIT = 20000

CLAIMS = (
    "skip_clear_on_expire",
    "clear_only_base",
    "clear_on_active",
    "strict_le_expire",
    "return_elapsed_instead",
    "signed_compare",
)


def s32(v):
    v &= 0xFFFFFFFF
    return v - 0x100000000 if (v & 0x80000000) else v


def model(base, length, now, defect=None):
    base &= 0xFFFFFFFF
    length &= 0xFFFFFFFF
    now &= 0xFFFFFFFF
    deadline = (base + length) & 0xFFFFFFFF

    if defect == "signed_compare":
        active = s32(now) < s32(deadline)
    elif defect == "strict_le_expire":
        active = now <= deadline
    else:
        active = now < deadline

    if not active:
        if defect == "skip_clear_on_expire":
            return (0, base, length)
        if defect == "clear_only_base":
            return (0, 0, length)
        return (0, 0, 0)

    if defect == "return_elapsed_instead":
        rem = (now - base) & 0xFFFFFFFF
    else:
        rem = (deadline - now) & 0xFFFFFFFF

    if defect == "clear_on_active":
        return (rem, 0, 0)
    return (rem, base, length)


def fixed_cases():
    return [
        (1000, 500, 1000),
        (1000, 500, 1200),
        (1000, 500, 1499),
        (1000, 500, 1500),
        (1000, 500, 2000),
        (1000, 0, 1000),
        (0x7FFFFFF0, 0x20, 0x7FFFFFF8),
        (0x80000000, 0x100, 0x7FFFFFFF),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    for _ in range(count):
        base = rng.getrandbits(32)
        length = rng.choice((0, 1, 100, 5000, rng.getrandbits(16)))
        deadline = (base + length) & 0xFFFFFFFF
        now = rng.choice((
            (deadline - 1) & 0xFFFFFFFF,
            deadline,
            (deadline + 1) & 0xFFFFFFFF,
            rng.getrandbits(32),
        ))
        cases.append((base, length, now))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x44DFB0)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    pair = machine.alloc(0x10)
    state = {"now": 0}

    iat_slot = machine.r32(IAT_GET_TICK_COUNT)
    machine.slots[iat_slot] = ("GetTickCount", lambda e: (state["now"], 0))

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for base, length, now in cases:
        machine.w32(pair, base)
        machine.w32(pair + 4, length)
        state["now"] = now
        eax = machine.call(FUNC, ecx=pair, limit=CALL_LIMIT)
        actuals.append((eax & 0xFFFFFFFF, machine.r32(pair), machine.r32(pair + 4)))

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
