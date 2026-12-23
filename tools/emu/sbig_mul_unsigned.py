#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_0052a430: Multiply SBig by a uint32 using a temporary SBig.

    cd tools/emu && .venv/bin/python sbig_mul_unsigned.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 0052a430
"""

import argparse
import hashlib
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x0052A430
SBIG_NEW = 0x00423950
SBIG_FROM_U32 = 0x004238B0
SBIG_MUL = 0x00424F10
SBIG_DELETE = 0x00424E40
CALL_LIMIT = 20000

CLAIMS = (
    "skip_sbig_new",
    "wrong_from_u32_val",
    "swap_out_and_a",
    "swap_a_and_tmp",
    "skip_sbig_delete",
    "delete_before_mul",
)


def model(out_ptr, a_ptr, u_val, tmp_handle, defect=None):
    events = []
    if defect != "skip_sbig_new":
        events.append(("new",))
    u_arg = (u_val ^ 1) if defect == "wrong_from_u32_val" else u_val
    events.append(("from_u32", tmp_handle, u_arg))
    if defect == "swap_out_and_a":
        mul_ev = ("mul", a_ptr, out_ptr, tmp_handle)
    elif defect == "swap_a_and_tmp":
        mul_ev = ("mul", out_ptr, tmp_handle, a_ptr)
    else:
        mul_ev = ("mul", out_ptr, a_ptr, tmp_handle)
    if defect == "delete_before_mul":
        events.append(("delete", tmp_handle))
        events.append(mul_ev)
    else:
        events.append(mul_ev)
        if defect != "skip_sbig_delete":
            events.append(("delete", tmp_handle))
    return tuple(events)


def fixed_cases():
    return [
        (0x1000, 0x2000, 0, 0x9000),
        (0x1001, 0x2001, 1, 0x9001),
        (0x1002, 0x2002, 0xFFFFFFFF, 0x9002),
        (0x3000, 0x4000, 42, 0x9003),
        (0x5000, 0x6000, 0xDEADBEEF, 0x9004),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    for _ in range(count):
        cases.append((
            rng.getrandbits(32),
            rng.getrandbits(32),
            rng.getrandbits(32),
            rng.getrandbits(32),
        ))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x52A430)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    state = {"events": [], "tmp": 0}

    def on_new(e):
        e.w32(e.arg(0), state["tmp"])
        state["events"].append(("new",))
        return 0

    def on_from_u32(e):
        state["events"].append(("from_u32", e.arg(0), e.arg(1)))
        return 0

    def on_mul(e):
        state["events"].append(("mul", e.arg(0), e.arg(1), e.arg(2)))
        return 0

    def on_delete(e):
        state["events"].append(("delete", e.arg(0)))
        return 0

    machine.hook(SBIG_NEW, on_new, 1)
    machine.hook(SBIG_FROM_U32, on_from_u32, 2)
    machine.hook(SBIG_MUL, on_mul, 3)
    machine.hook(SBIG_DELETE, on_delete, 1)

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for out_ptr, a_ptr, u_val, tmp_handle in cases:
        state["events"].clear()
        state["tmp"] = tmp_handle
        machine.call(FUNC, u_val, ecx=out_ptr, edx=a_ptr, limit=CALL_LIMIT)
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
