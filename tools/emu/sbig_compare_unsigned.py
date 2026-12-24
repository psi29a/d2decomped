#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_0052a2f0: Compare SBig against a uint32 using a temporary SBig.

    cd tools/emu && .venv/bin/python sbig_compare_unsigned.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 0052a2f0
"""

import argparse
import hashlib
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x0052A2F0
SBIG_NEW = 0x00423950
SBIG_FROM_U32 = 0x004238B0
SBIG_COMPARE = 0x00421530
SBIG_DELETE = 0x00424E40
CALL_LIMIT = 20000

CLAIMS = (
    "skip_sbig_new",
    "wrong_from_u32_val",
    "swap_compare_operands",
    "skip_sbig_delete",
    "return_delete_ret_instead",
    "delete_before_compare",
)


def model(a_ptr, u_val, tmp_handle, cmp_ret, del_ret, defect=None):
    events = []
    if defect != "skip_sbig_new":
        events.append(("new",))
    u_arg = (u_val ^ 1) if defect == "wrong_from_u32_val" else u_val
    events.append(("from_u32", tmp_handle, u_arg))
    c0, c1 = (tmp_handle, a_ptr) if defect == "swap_compare_operands" else (a_ptr, tmp_handle)
    if defect == "delete_before_compare":
        events.append(("delete", tmp_handle))
        events.append(("compare", c0, c1))
    else:
        events.append(("compare", c0, c1))
        if defect != "skip_sbig_delete":
            events.append(("delete", tmp_handle))
    ret = del_ret if defect == "return_delete_ret_instead" else cmp_ret
    return (ret, tuple(events))


def fixed_cases():
    return [
        (0x1000, 0, 0x9000, 0, 0x55),
        (0x1001, 1, 0x9001, 1, 0x66),
        (0x1002, 0xFFFFFFFF, 0x9002, 0xFFFFFFFF, 0x77),
        (0x2000, 42, 0x9003, 0x1234, 0x00),
        (0x3000, 0xDEADBEEF, 0x9004, 0x0000, 0x01),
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
            rng.getrandbits(32),
        ))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x52A2F0)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    state = {"events": [], "tmp": 0, "cmp_ret": 0, "del_ret": 0}

    def on_new(e):
        out_ptr = e.arg(0)
        e.w32(out_ptr, state["tmp"])
        state["events"].append(("new",))
        return 0

    def on_from_u32(e):
        state["events"].append(("from_u32", e.arg(0), e.arg(1)))
        return 0

    def on_compare(e):
        state["events"].append(("compare", e.arg(0), e.arg(1)))
        return state["cmp_ret"]

    def on_delete(e):
        state["events"].append(("delete", e.arg(0)))
        return state["del_ret"]

    machine.hook(SBIG_NEW, on_new, 1)
    machine.hook(SBIG_FROM_U32, on_from_u32, 2)
    machine.hook(SBIG_COMPARE, on_compare, 2)
    machine.hook(SBIG_DELETE, on_delete, 1)

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for a_ptr, u_val, tmp_handle, cmp_ret, del_ret in cases:
        state["events"].clear()
        state["tmp"] = tmp_handle
        state["cmp_ret"] = cmp_ret
        state["del_ret"] = del_ret
        eax = machine.call(FUNC, ecx=a_ptr, edx=u_val, limit=CALL_LIMIT)
        actuals.append((eax & 0xFFFFFFFF, tuple(state["events"])))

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
