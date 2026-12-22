#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_0047d430: Load AutoMapFade from registry, reset to 0 via automap_fade_value_set when > 4, and store resolve_state_7a51a8() at [ctx+0x124].

    cd tools/emu && .venv/bin/python automap_fade_load_reg.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 0047d430
"""

import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x0047D430
REG_LOAD_DWORD = 0x00414F10
FADE_SET = 0x004576F0
FADE_RESOLVE = 0x004576C0
STR_DIABLO = 0x006CC8B8
STR_KEY = 0x006D66A0
CALL_LIMIT = 20000

CLAIMS = (
    "wrong_bound_ge4",
    "always_call_set",
    "never_call_set",
    "wrong_reg_key",
    "wrong_field_offset",
    "wrong_set_arg",
)


def model(reg_val, res_ret, defect=None):
    key = STR_DIABLO if defect == "wrong_reg_key" else STR_KEY
    val = reg_val & 0xFFFFFFFF
    if defect == "always_call_set":
        call_set = True
    elif defect == "never_call_set":
        call_set = False
    elif defect == "wrong_bound_ge4":
        call_set = val >= 4
    else:
        call_set = val > 4
    set_arg = (1 if defect == "wrong_set_arg" else 0) if call_set else None
    off = 0x120 if defect == "wrong_field_offset" else 0x124
    return (res_ret & 0xFFFFFFFF, (STR_DIABLO, key, 0), set_arg, off, res_ret & 0xFFFFFFFF)


def fixed_cases():
    return [
        (0, 0x10),
        (4, 0x20),
        (5, 0x30),
        (0xFFFFFFFF, 0x40),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    for _ in range(count):
        rv = rng.choice((0, 1, 3, 4, 5, 6, rng.getrandbits(32)))
        cases.append((rv, rng.getrandbits(32)))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x47D430)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    ctx = machine.alloc(0x200)
    state = {"reg_call": None, "set_arg": None, "reg_val": 0, "res_ret": 0}

    def on_reg(e):
        state["reg_call"] = (e.arg(0), e.arg(1), e.arg(2))
        e.w32(e.arg(3), state["reg_val"])
        return 1

    def on_set(e):
        state["set_arg"] = e.mu.reg_read(UC_X86_REG_ECX)
        return 0

    def on_res(e):
        return state["res_ret"]

    machine.hook(REG_LOAD_DWORD, on_reg, 4)
    machine.hook(FADE_SET, on_set, 0)
    machine.hook(FADE_RESOLVE, on_res, 0)

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for rv, rr in cases:
        machine.mu.mem_write(ctx, b"\x00" * 0x200)
        state["reg_call"] = None
        state["set_arg"] = None
        state["reg_val"] = rv
        state["res_ret"] = rr
        eax = machine.call(FUNC, ecx=ctx, limit=CALL_LIMIT)
        assert machine.r32(ctx + 0x120) == 0
        actuals.append((eax & 0xFFFFFFFF, state["reg_call"], state["set_arg"], 0x124, machine.r32(ctx + 0x124)))

    for idx, ((rv, rr), act) in enumerate(zip(cases, actuals, strict=True)):
        exp = model(rv, rr)
        assert act == exp, f"case {idx} mismatch: actual={act} expected={exp}"

    if args.mutation_check:
        for defect in CLAIMS:
            caught = any(
                act != model(rv, rr, defect=defect)
                for (rv, rr), act in zip(cases, actuals, strict=True)
            )
            assert caught, f"mutation not caught: {defect}"

    print(
        f"OK: {len(cases)} cases, {len(CLAIMS)} mutations"
        if args.mutation_check
        else f"OK: {len(cases)} cases"
    )


if __name__ == "__main__":
    main()
