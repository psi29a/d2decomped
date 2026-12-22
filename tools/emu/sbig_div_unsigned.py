#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_0052a470: Perform sbig_div(dst, lhs, rhs_u32) using a temporary SBig value.

    cd tools/emu && .venv/bin/python sbig_div_unsigned.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 0052a470
"""

import argparse
import hashlib
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x0052A470
SBIG_NEW = 0x00423950
SBIG_FROM_UNSIGNED = 0x004238B0
SBIG_OP = 0x00424E70
SBIG_DELETE = 0x00424E40
CALL_LIMIT = 20000

CLAIMS = (
    "skip_alloc_tmp",
    "wrong_from_unsigned_order",
    "swap_op_lhs_rhs",
    "wrong_op_dst",
    "skip_op_call",
    "skip_delete_tmp",
)


def fixed_cases():
    return [
        (0x1000, 0x2000, 0, 0xABCD0001),
        (0x1004, 0x2004, 1, 0xABCD0002),
        (0x1008, 0x2008, 0xFFFFFFFF, 0xABCD0003),
        (0x3000, 0x4000, 0x12345678, 0xABCD0004),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    return [
        (
            rng.getrandbits(32),
            rng.getrandbits(32),
            rng.getrandbits(32),
            rng.getrandbits(32),
        )
        for _ in range(count)
    ]


def model(dst, lhs, rhs_u32, tmp_handle, defect=None):
    d = dst & 0xFFFFFFFF
    a = lhs & 0xFFFFFFFF
    r = rhs_u32 & 0xFFFFFFFF
    t = tmp_handle & 0xFFFFFFFF
    events = []
    if defect != "skip_alloc_tmp":
        events.append(("new", True))
    if defect == "wrong_from_unsigned_order":
        events.append(("from_u", r, t))
    else:
        events.append(("from_u", t, r))
    if defect != "skip_op_call":
        op_dst = a if defect == "wrong_op_dst" else d
        if defect == "swap_op_lhs_rhs":
            events.append(("op", op_dst, t, a))
        else:
            events.append(("op", op_dst, a, t))
    if defect != "skip_delete_tmp":
        events.append(("del", t))
    return tuple(events)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x0052A470)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    state = {"events": [], "tmp_handle": 0}

    def on_new(e):
        out_ptr = e.arg(0)
        e.w32(out_ptr, state["tmp_handle"])
        state["events"].append(("new", out_ptr != 0))
        return 0

    def on_from_u(e):
        state["events"].append(("from_u", e.arg(0), e.arg(1)))
        return 0

    def on_op(e):
        state["events"].append(("op", e.arg(0), e.arg(1), e.arg(2)))
        return 0

    def on_del(e):
        state["events"].append(("del", e.arg(0)))
        return 0

    machine.hook(SBIG_NEW, on_new, 1)
    machine.hook(SBIG_FROM_UNSIGNED, on_from_u, 2)
    machine.hook(SBIG_OP, on_op, 3)
    machine.hook(SBIG_DELETE, on_del, 1)

    cases = fixed_cases() + gen_cases(args.count, args.seed)
    actuals = []
    for dst, lhs, rhs_u32, tmp_handle in cases:
        state["events"].clear()
        state["tmp_handle"] = tmp_handle
        machine.call(FUNC, rhs_u32, ecx=dst, edx=lhs, limit=CALL_LIMIT)
        actuals.append(tuple(state["events"]))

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
