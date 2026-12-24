#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_0046bf90: Reset client countdown/lighting globals and memset(0x7a742c, 0, 0x2c).

    cd tools/emu && .venv/bin/python client_countdown_state_reset.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 0046bf90
"""

import argparse
import hashlib
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x0046BF90
MEMSET = 0x00681EF0
BUF_ADDR = 0x007A742C
BUF_SIZE = 0x2C
ZERO_GLOBALS = (0x007A745C, 0x007A7460, 0x007A7464, 0x007A7468)
NEG1_GLOBALS = (0x007129CC, 0x007129D4)
CALL_LIMIT = 5000

CLAIMS = (
    "skip_memset",
    "wrong_memset_size",
    "wrong_memset_fill",
    "zero_7129cc_not_neg1",
    "zero_7129d4_not_neg1",
    "skip_clear_7a7468",
)


def model(init_vals, defect=None):
    zeros = [0, 0, 0, 0]
    if defect == "skip_clear_7a7468":
        zeros[3] = init_vals[3]
    neg1s = [0xFFFFFFFF, 0xFFFFFFFF]
    if defect == "zero_7129cc_not_neg1":
        neg1s[0] = 0
    if defect == "zero_7129d4_not_neg1":
        neg1s[1] = 0
    if defect == "skip_memset":
        calls = ()
    else:
        fill = 0xFF if defect == "wrong_memset_fill" else 0
        size = 0x28 if defect == "wrong_memset_size" else BUF_SIZE
        calls = ((BUF_ADDR, fill, size),)
    return (tuple(zeros), tuple(neg1s), calls)


def fixed_cases():
    return [
        (0x11, 0x22, 0x33, 0x44, 0x55, 0x66),
        (0xFFFFFFFF, 0xFFFFFFFF, 0xFFFFFFFF, 0xFFFFFFFF, 0, 0),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    out = list(fixed_cases())
    for _ in range(count):
        out.append(tuple(rng.getrandbits(32) for _ in range(6)))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x46BF90)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    state = {"calls": []}

    def on_memset(e):
        state["calls"].append((e.arg(0), e.arg(1), e.arg(2)))
        return e.arg(0)

    machine.hook(MEMSET, on_memset, 0)

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for init_vals in cases:
        state["calls"].clear()
        for addr, val in zip(ZERO_GLOBALS, init_vals[:4], strict=True):
            machine.w32(addr, val)
        for addr, val in zip(NEG1_GLOBALS, init_vals[4:], strict=True):
            machine.w32(addr, val)
        machine.call(FUNC, limit=CALL_LIMIT)
        zeros = tuple(machine.r32(a) for a in ZERO_GLOBALS)
        neg1s = tuple(machine.r32(a) for a in NEG1_GLOBALS)
        actuals.append((zeros, neg1s, tuple(state["calls"])))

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
