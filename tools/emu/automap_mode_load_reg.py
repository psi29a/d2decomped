#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_0047d3b0: Load AutoMapMode from registry, clamp > 2 to 0, apply via automap_size_option, and store getter result at [ctx+0x124].

    cd tools/emu && .venv/bin/python automap_mode_load_reg.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 0047d3b0
"""

import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x0047D3B0
REG_LOAD_DWORD = 0x00414F10
AUTOMAP_SET = 0x0045A720
AUTOMAP_GET = 0x0045A710
STR_DIABLO = 0x006CC8B8
STR_KEY = 0x006D73E8
CALL_LIMIT = 20000

CLAIMS = (
    "wrong_clamp_bound",
    "no_clamp",
    "wrong_reg_key",
    "wrong_field_offset",
    "skip_set_call",
    "store_raw_instead_of_get",
)


def model(reg_val, get_ret, defect=None):
    key = STR_DIABLO if defect == "wrong_reg_key" else STR_KEY
    val = reg_val & 0xFFFFFFFF
    if defect == "no_clamp":
        clamped = val
    elif defect == "wrong_clamp_bound":
        clamped = 0 if val >= 2 else val
    else:
        clamped = 0 if val > 2 else val
    set_arg = None if defect == "skip_set_call" else clamped
    stored = clamped if defect == "store_raw_instead_of_get" else (get_ret & 0xFFFFFFFF)
    off = 0x120 if defect == "wrong_field_offset" else 0x124
    return (get_ret & 0xFFFFFFFF, (STR_DIABLO, key, 0), set_arg, off, stored)


def fixed_cases():
    return [
        (0, 0x10),
        (1, 0x20),
        (2, 0x30),
        (3, 0x40),
        (0xFFFFFFFF, 0x50),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    for _ in range(count):
        reg_val = rng.choice((0, 1, 2, 3, 4, rng.getrandbits(32)))
        cases.append((reg_val, rng.getrandbits(32)))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x47D3B0)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    ctx = machine.alloc(0x200)
    state = {"reg_call": None, "set_arg": None, "reg_val": 0, "get_ret": 0}

    def on_reg(e):
        state["reg_call"] = (e.arg(0), e.arg(1), e.arg(2))
        e.w32(e.arg(3), state["reg_val"])
        return 1

    def on_set(e):
        state["set_arg"] = e.mu.reg_read(UC_X86_REG_ECX)
        return 0

    def on_get(e):
        return state["get_ret"]

    machine.hook(REG_LOAD_DWORD, on_reg, 4)
    machine.hook(AUTOMAP_SET, on_set, 0)
    machine.hook(AUTOMAP_GET, on_get, 0)

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for rv, gr in cases:
        machine.mu.mem_write(ctx, b"\x00" * 0x200)
        state["reg_call"] = None
        state["set_arg"] = None
        state["reg_val"] = rv
        state["get_ret"] = gr
        eax = machine.call(FUNC, ecx=ctx, limit=CALL_LIMIT)
        assert machine.r32(ctx + 0x120) == 0
        actuals.append((eax & 0xFFFFFFFF, state["reg_call"], state["set_arg"], 0x124, machine.r32(ctx + 0x124)))

    for idx, ((rv, gr), act) in enumerate(zip(cases, actuals, strict=True)):
        exp = model(rv, gr)
        assert act == exp, f"case {idx} mismatch: actual={act} expected={exp}"

    if args.mutation_check:
        for defect in CLAIMS:
            caught = any(
                act != model(rv, gr, defect=defect)
                for (rv, gr), act in zip(cases, actuals, strict=True)
            )
            assert caught, f"mutation not caught: {defect}"

    print(
        f"OK: {len(cases)} cases, {len(CLAIMS)} mutations"
        if args.mutation_check
        else f"OK: {len(cases)} cases"
    )


if __name__ == "__main__":
    main()
