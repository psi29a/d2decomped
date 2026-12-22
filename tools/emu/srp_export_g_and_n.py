#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_00528550: Export SRP generator g and modulus N from an SRP context.

    cd tools/emu && .venv/bin/python srp_export_g_and_n.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 00528550
"""

import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x00528550
EXPORT_BN = 0x0052A2A0
CALL_LIMIT = 20000

CLAIMS = (
    "ignore_init_flag",
    "swap_g_and_n_fields",
    "wrong_max_len",
    "skip_write_g_len",
    "skip_write_n_len",
    "return_zero_on_success",
)


def model(init_flag, g_bn, n_bn, g_out, n_out, g_ret, n_ret, init_gl, init_nl, defect=None):
    if init_flag == 0 and defect != "ignore_init_flag":
        return (0, (), init_gl, init_nl)
    mlen = 0x10 if defect == "wrong_max_len" else 0x20
    first_bn, second_bn = (n_bn, g_bn) if defect == "swap_g_and_n_fields" else (g_bn, n_bn)
    calls = (
        (first_bn, g_out, mlen),
        (second_bn, n_out, mlen),
    )
    out_gl = init_gl if defect == "skip_write_g_len" else g_ret
    out_nl = init_nl if defect == "skip_write_n_len" else n_ret
    ret = 0 if defect == "return_zero_on_success" else 1
    return (ret, calls, out_gl, out_nl)


def fixed_cases():
    return [
        (0, 0x1111, 0x2222, 0x3333, 0x4444, 1, 32, 0xAAAA, 0xBBBB),
        (1, 0x1111, 0x2222, 0x3333, 0x4444, 1, 32, 0xAAAA, 0xBBBB),
        (0x77, 0x5555, 0x6666, 0x7777, 0x8888, 4, 20, 0, 0),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    for _ in range(count):
        flag = 0 if rng.random() < 0.3 else rng.randint(1, 0xFFFFFFFF)
        cases.append((
            flag,
            rng.getrandbits(32),
            rng.getrandbits(32),
            rng.getrandbits(32),
            rng.getrandbits(32),
            rng.randint(1, 32),
            rng.randint(1, 32),
            rng.getrandbits(32),
            rng.getrandbits(32),
        ))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x528550)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    ctx_holder = machine.alloc(0x10)
    ctx = machine.alloc(0x20)
    g_len_buf = machine.alloc(0x10)
    n_len_buf = machine.alloc(0x10)
    machine.w32(ctx_holder, ctx)
    state = {"rets": [], "calls": []}

    def h_export(e):
        ecx = e.mu.reg_read(UC_X86_REG_ECX)
        edx = e.mu.reg_read(UC_X86_REG_EDX)
        state["calls"].append((ecx, edx, e.arg(0)))
        return state["rets"].pop(0)

    machine.hook(EXPORT_BN, h_export, 1)

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for flag, g_bn, n_bn, g_out, n_out, g_ret, n_ret, init_gl, init_nl in cases:
        state["rets"] = [g_ret, n_ret]
        state["calls"] = []
        machine.w32(ctx + 0, flag)
        machine.w32(ctx + 4, g_bn)
        machine.w32(ctx + 8, n_bn)
        machine.w32(g_len_buf, init_gl)
        machine.w32(n_len_buf, init_nl)
        eax = machine.call(FUNC, g_len_buf, g_out, n_len_buf, n_out, ecx=ctx_holder, limit=CALL_LIMIT)
        actuals.append((
            eax & 0xFFFFFFFF,
            tuple(state["calls"]),
            machine.r32(g_len_buf),
            machine.r32(n_len_buf),
        ))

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
