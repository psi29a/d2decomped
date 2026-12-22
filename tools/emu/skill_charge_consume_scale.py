#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_004f2160: Decrement skill charge count and scale unit animation position (+0x44) by 100%.

    cd tools/emu && .venv/bin/python skill_charge_consume_scale.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 004f2160
"""

import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x004F2160
FN_GET_CTX = 0x00620250
FN_CHECK = 0x004648F0
FN_GET_COUNT = 0x006444A0
FN_SET_COUNT = 0x00644560
FN_SCALE = 0x004C76D0
CALL_LIMIT = 20000

CLAIMS = (
    "return_1_on_null_ctx",
    "return_1_on_check_fail",
    "use_ge_zero_instead_of_gt",
    "no_decrement_count",
    "wrong_scale_percent",
    "skip_scale_call",
)


def s32(v):
    v &= 0xFFFFFFFF
    return v - 0x100000000 if (v & 0x80000000) else v


def fixed_cases():
    # (unit, ctx_ret, check_ret, count_ret)
    return [
        (0x10001000, 0, 1, 5),
        (0x10001000, 0x20002000, 0, 5),
        (0x10001000, 0x20002000, 1, 0),
        (0x10001000, 0x20002000, 1, 1),
        (0x10001000, 0x20002000, 1, 2),
        (0x30003000, 0x40004000, 1, 0xFFFFFFFF),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    return [
        (
            rng.getrandbits(32),
            rng.choice((0, rng.getrandbits(32) | 1)),
            rng.choice((0, 1, 2)),
            rng.choice((-5, 0, 1, 2, 10, 100)),
        )
        for _ in range(count)
    ]


def model(unit, ctx_ret, check_ret, count_ret, defect=None):
    u = unit & 0xFFFFFFFF
    ctx = ctx_ret & 0xFFFFFFFF
    events = [("get_ctx", u)]
    if ctx == 0:
        return (1 if defect == "return_1_on_null_ctx" else 0, tuple(events))
    events.append(("check", u))
    if check_ret == 0:
        return (1 if defect == "return_1_on_check_fail" else 0, tuple(events))
    events.append(("get_count", ctx))
    rem = s32(count_ret) if defect == "no_decrement_count" else s32(count_ret - 1)
    cond = (rem >= 0) if defect == "use_ge_zero_instead_of_gt" else (rem > 0)
    if cond:
        events.append(("set_count", ctx, rem & 0xFFFFFFFF))
        if defect != "skip_scale_call":
            pct = 0x63 if defect == "wrong_scale_percent" else 0x64
            events.append(("scale", u, pct))
    return (1, tuple(events))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x4F2160)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    state = {"events": [], "ctx": 0, "check": 0, "count": 0}

    def on_ctx(e):
        state["events"].append(("get_ctx", e.arg(0)))
        return state["ctx"]

    def on_check(e):
        state["events"].append(("check", e.mu.reg_read(UC_X86_REG_ECX) & 0xFFFFFFFF))
        return state["check"]

    def on_get_count(e):
        state["events"].append(("get_count", e.arg(0)))
        return state["count"] & 0xFFFFFFFF

    def on_set_count(e):
        state["events"].append(("set_count", e.arg(0), e.arg(1)))
        return 0

    def on_scale(e):
        ecx = e.mu.reg_read(UC_X86_REG_ECX) & 0xFFFFFFFF
        edx = e.mu.reg_read(UC_X86_REG_EDX) & 0xFFFFFFFF
        state["events"].append(("scale", ecx, edx))
        return 0

    machine.hook(FN_GET_CTX, on_ctx, 1)
    machine.hook(FN_CHECK, on_check, 0)
    machine.hook(FN_GET_COUNT, on_get_count, 1)
    machine.hook(FN_SET_COUNT, on_set_count, 2)
    machine.hook(FN_SCALE, on_scale, 0)

    cases = fixed_cases() + gen_cases(args.count, args.seed)
    actuals = []
    for unit, ctx_ret, check_ret, count_ret in cases:
        state["events"].clear()
        state["ctx"] = ctx_ret
        state["check"] = check_ret
        state["count"] = count_ret
        eax = machine.call(FUNC, 0, ecx=unit, limit=CALL_LIMIT)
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
