#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_0057f1f0: Set path coordinates from [ctx+0x2c] and notify unit.

    cd tools/emu && .venv/bin/python unit_path_coords_apply.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 0057f1f0
"""

import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EAX

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x0057F1F0
FN_FMT_LINE = 0x00408090
FN_LOG_FATAL = 0x00408A60
FN_EXIT = 0x00681E09
FN_SET_COORDS = 0x00648AD0
FN_APPLY = 0x0057F090
CALL_LIMIT = 20000

CLAIMS = (
    "wrong_fatal_line",
    "wrong_exit_code",
    "swap_a1_a2",
    "wrong_ctx_field",
    "wrong_a0_in_eax",
    "skip_apply",
)


def fixed_cases():
    # (unit, ctx_f2c, a0, a1, a2, apply_ret)
    return [
        (0, 0x1111, 0xAA, 0xBB, 0xCC, 0xDD),
        (0x10001000, 0x20002000, 1, 10, 20, 42),
        (0x30003000, 0x40004000, 0x1234, 0x5678, 0x9ABC, 0xDEF0),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    return [
        (
            0 if rng.random() < 0.2 else (rng.getrandbits(32) | 1),
            rng.getrandbits(32),
            rng.getrandbits(32),
            rng.getrandbits(32),
            rng.getrandbits(32),
            rng.getrandbits(32),
        )
        for _ in range(count)
    ]


def model(unit, ctx_f2c, a0, a1, a2, apply_ret, defect=None):
    if unit == 0:
        line = 0x17D if defect == "wrong_fatal_line" else 0x17C
        code = 0 if defect == "wrong_exit_code" else 0xFFFFFFFF
        events = (("fmt", line), ("fatal", 0x006CC837, 0x88880000), ("exit", code))
        return (True, None, events)
    f2c = ((ctx_f2c + 1) & 0xFFFFFFFF) if defect == "wrong_ctx_field" else (ctx_f2c & 0xFFFFFFFF)
    x, y = (a2, a1) if defect == "swap_a1_a2" else (a1, a2)
    events = [("set_coords", f2c, x & 0xFFFFFFFF, y & 0xFFFFFFFF)]
    if defect != "skip_apply":
        v0 = ((a0 + 1) & 0xFFFFFFFF) if defect == "wrong_a0_in_eax" else (a0 & 0xFFFFFFFF)
        events.append(("apply", v0, unit & 0xFFFFFFFF))
    return (False, apply_ret & 0xFFFFFFFF, tuple(events))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x57F1F0)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    ctx_buf = machine.alloc(0x40)
    state = {"events": [], "exited": False, "apply_ret": 0}

    def on_fmt(e):
        state["events"].append(("fmt", e.arg(0)))
        return 0x88880000

    def on_fatal(e):
        state["events"].append(("fatal", e.arg(0), e.arg(1)))
        return 0

    def on_exit(e):
        state["events"].append(("exit", e.arg(0)))
        state["exited"] = True
        e.mu.emu_stop()
        return 0

    def on_set_coords(e):
        state["events"].append(("set_coords", e.arg(0), e.arg(1), e.arg(2)))
        return 0

    def on_apply(e):
        eax = e.mu.reg_read(UC_X86_REG_EAX) & 0xFFFFFFFF
        state["events"].append(("apply", eax, e.arg(0)))
        return state["apply_ret"]

    machine.hook(FN_FMT_LINE, on_fmt, 0)
    machine.hook(FN_LOG_FATAL, on_fatal, 0)
    machine.hook(FN_EXIT, on_exit, 0)
    machine.hook(FN_SET_COORDS, on_set_coords, 3)
    machine.hook(FN_APPLY, on_apply, 1)

    cases = fixed_cases() + gen_cases(args.count, args.seed)
    actuals = []
    for unit, ctx_f2c, a0, a1, a2, apply_ret in cases:
        state["events"].clear()
        state["exited"] = False
        state["apply_ret"] = apply_ret
        machine.w32(ctx_buf + 0x2C, ctx_f2c)
        eax = machine.call(FUNC, a0, a1, a2, ecx=unit, edx=ctx_buf, limit=CALL_LIMIT)
        ret = None if state["exited"] else (eax & 0xFFFFFFFF)
        actuals.append((state["exited"], ret, tuple(state["events"])))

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
