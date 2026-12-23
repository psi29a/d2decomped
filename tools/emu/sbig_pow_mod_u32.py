#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_0052a5b0: Modular exponentiation with an unsigned 32-bit exponent via temporary SBig.

    cd tools/emu && .venv/bin/python sbig_pow_mod_u32.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 0052a5b0
"""

import argparse
import hashlib
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x0052A5B0
FN_NEW = 0x00423950
FN_FROM_U32 = 0x004238B0
FN_POW_MOD = 0x00425330
FN_DELETE = 0x00424E40
CALL_LIMIT = 20000

CLAIMS = (
    "skip_new_call",
    "swap_from_unsigned_args",
    "swap_out_base",
    "swap_tmp_mod",
    "skip_delete_call",
    "delete_before_pow",
)


def model(out_h, base_h, exp_u32, mod_h, tmp_h, defect=None):
    calls = []
    if defect != "skip_new_call":
        calls.append(("new", tmp_h))
    if defect == "swap_from_unsigned_args":
        calls.append(("from_u32", exp_u32, tmp_h))
    else:
        calls.append(("from_u32", tmp_h, exp_u32))

    pow_call = (
        ("pow_mod", base_h, out_h, tmp_h, mod_h)
        if defect == "swap_out_base"
        else ("pow_mod", out_h, base_h, mod_h, tmp_h)
        if defect == "swap_tmp_mod"
        else ("pow_mod", out_h, base_h, tmp_h, mod_h)
    )
    del_call = ("delete", tmp_h)

    if defect == "delete_before_pow":
        calls.append(del_call)
        calls.append(pow_call)
    else:
        calls.append(pow_call)
        if defect != "skip_delete_call":
            calls.append(del_call)
    return tuple(calls)


def fixed_cases():
    return [
        (0x1001, 0x2002, 0, 0x3003, 0x4004),
        (0x1001, 0x2002, 1, 0x3003, 0x4004),
        (0x1111, 0x2222, 65537, 0x3333, 0x4444),
        (0xAAAA, 0xBBBB, 0xFFFFFFFF, 0xCCCC, 0xDDDD),
        (0x00000010, 0x00000020, 0x80000000, 0x00000030, 0x00000040),
        (0x00000001, 0x00000002, 0x00000003, 0x00000004, 0x00000005),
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
    ap.add_argument("--seed", type=int, default=0x52A5B0)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    state = {"tmp_h": 0}
    log = []

    def h_new(e):
        out_ptr = e.arg(0)
        e.w32(out_ptr, state["tmp_h"])
        log.append(("new", state["tmp_h"]))
        return 0

    def h_from_u32(e):
        log.append(("from_u32", e.arg(0), e.arg(1)))
        return 0

    def h_pow_mod(e):
        log.append(("pow_mod", e.arg(0), e.arg(1), e.arg(2), e.arg(3)))
        return 0

    def h_delete(e):
        log.append(("delete", e.arg(0)))
        return 0

    machine.hook(FN_NEW, h_new, 1)
    machine.hook(FN_FROM_U32, h_from_u32, 2)
    machine.hook(FN_POW_MOD, h_pow_mod, 4)
    machine.hook(FN_DELETE, h_delete, 1)

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for out_h, base_h, exp_u32, mod_h, tmp_h in cases:
        log.clear()
        state["tmp_h"] = tmp_h & 0xFFFFFFFF
        machine.call(FUNC, exp_u32, mod_h, ecx=out_h, edx=base_h, limit=CALL_LIMIT)
        actuals.append(tuple(log))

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
