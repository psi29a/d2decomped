#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_00403f60: Install or restore the top-level Win32 unhandled exception filter.

    cd tools/emu && .venv/bin/python exception_filter_install.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 00403f60
"""

import argparse
import hashlib
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x00403F60
FILTER_STUB = 0x00403E90
IAT_SET_UEF = 0x006CC2B4
DAT_HANDLER = 0x00992B10
DAT_CTX = 0x00992B14
DAT_PREV = 0x00992B18
CALL_LIMIT = 20000

CLAIMS = (
    "skip_store_handler",
    "skip_store_ctx",
    "wrong_installed_filter",
    "skip_save_prev_filter",
    "restore_when_prev_zero",
    "skip_clear_prev_on_restore",
)


def fixed_cases():
    return [
        (0, 0x1111, 0, 0x9999),
        (0, 0x2222, 0x5555, 0x9999),
        (0x1234, 0x3333, 0, 0x7777),
        (0x5678, 0x4444, 0x8888, 0xAAAA),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    out = []
    for _ in range(count):
        handler = 0 if rng.random() < 0.4 else (rng.getrandbits(32) | 1)
        ctx = rng.getrandbits(32)
        init_prev = 0 if rng.random() < 0.35 else (rng.getrandbits(32) | 1)
        uef_ret = rng.getrandbits(32)
        out.append((handler, ctx, init_prev, uef_ret))
    return out


def model(handler, ctx, init_prev, uef_ret, defect=None):
    h_out = 0xDEADBEEF if defect == "skip_store_handler" else (handler & 0xFFFFFFFF)
    c_out = 0xDEADBEEF if defect == "skip_store_ctx" else (ctx & 0xFFFFFFFF)
    if handler != 0:
        farg = (FILTER_STUB + 1) if defect == "wrong_installed_filter" else FILTER_STUB
        p_out = (init_prev & 0xFFFFFFFF) if defect == "skip_save_prev_filter" else (uef_ret & 0xFFFFFFFF)
        return (h_out, c_out, p_out, (("SetUEF", farg),))
    if init_prev == 0:
        if defect == "restore_when_prev_zero":
            return (h_out, c_out, 0, (("SetUEF", 0),))
        return (h_out, c_out, 0, ())
    p_out = (init_prev & 0xFFFFFFFF) if defect == "skip_clear_prev_on_restore" else 0
    return (h_out, c_out, p_out, (("SetUEF", init_prev & 0xFFFFFFFF),))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x403F60)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    state = {"events": [], "uef_ret": 0}

    def on_set_uef(e):
        state["events"].append(("SetUEF", e.arg(0)))
        return state["uef_ret"]

    machine.slots[machine.r32(IAT_SET_UEF)] = ("SetUnhandledExceptionFilter", lambda e: (on_set_uef(e), 1))

    cases = fixed_cases() + gen_cases(args.count, args.seed)
    actuals = []
    for handler, ctx, init_prev, uef_ret in cases:
        machine.w32(DAT_HANDLER, 0xDEADBEEF)
        machine.w32(DAT_CTX, 0xDEADBEEF)
        machine.w32(DAT_PREV, init_prev)
        state["events"].clear()
        state["uef_ret"] = uef_ret
        machine.call(FUNC, 0, ecx=handler, edx=ctx, limit=CALL_LIMIT)
        actuals.append((
            machine.r32(DAT_HANDLER),
            machine.r32(DAT_CTX),
            machine.r32(DAT_PREV),
            tuple(state["events"]),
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
