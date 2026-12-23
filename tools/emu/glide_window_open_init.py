#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_00509e90: Open Glide window and initialize depth/buffer state (slot +0x0c).

    cd tools/emu && .venv/bin/python glide_window_open_init.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 00509e90
"""

import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_EDI

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x00509E90
FN_OPEN = 0x00509BC0
G_IS_OPEN = 0x0087EFC8
G_FN_A = 0x0087EB88
G_FN_B = 0x0087EB90
G_CFG_PTR = 0x007C9148
CALL_LIMIT = 20000

CLAIMS = (
    "ignore_already_open",
    "return_0_when_already_open",
    "return_1_when_open_fails",
    "invert_flag_arg",
    "wrong_fn_a_arg",
    "skip_fn_b_call",
)


def fixed_cases():
    # (is_open, hwnd, mode, open_ret, cfg_flag)
    return [
        (1, 0x1000, 0, 1, 1),
        (0, 0x2000, 0, 0, 1),
        (0, 0x3000, 1, 1, 0),
        (0, 0x4000, 2, 1, 1),
        (0, 0x5000, 0, 1, 7),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    return [
        (
            rng.choice((0, 0, 1)),
            rng.getrandbits(32),
            rng.choice((0, 1, 2)),
            rng.choice((0, 1)),
            rng.choice((0, 1, 2, 0xFF)),
        )
        for _ in range(count)
    ]


def model(is_open, hwnd, mode, open_ret, cfg_flag, defect=None):
    if is_open != 0 and defect != "ignore_already_open":
        ret = 0 if defect == "return_0_when_already_open" else 1
        return (ret, ())
    events = [("open", mode & 0xFFFFFFFF, hwnd & 0xFFFFFFFF)]
    if open_ret == 0:
        ret = 1 if defect == "return_1_when_open_fails" else 0
        return (ret, tuple(events))
    a0 = 1 if defect == "wrong_fn_a_arg" else 0
    events.append(("fn_a", a0, 0, 0))
    if defect != "skip_fn_b_call":
        b_arg = (0 if cfg_flag != 0 else 1) if defect == "invert_flag_arg" else (1 if cfg_flag != 0 else 0)
        events.append(("fn_b", b_arg))
    return (1, tuple(events))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x509E90)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    stub_a = machine.alloc(16)
    stub_b = machine.alloc(16)
    cfg_buf = machine.alloc(0x20)
    machine.w32(G_FN_A, stub_a)
    machine.w32(G_FN_B, stub_b)
    machine.w32(G_CFG_PTR, cfg_buf)
    state = {"events": [], "open_ret": 0}

    def on_open(e):
        eax = e.mu.reg_read(UC_X86_REG_EAX) & 0xFFFFFFFF
        edi = e.mu.reg_read(UC_X86_REG_EDI) & 0xFFFFFFFF
        state["events"].append(("open", eax, edi))
        return state["open_ret"]

    def on_fn_a(e):
        state["events"].append(("fn_a", e.arg(0), e.arg(1), e.arg(2)))
        return 0

    def on_fn_b(e):
        state["events"].append(("fn_b", e.arg(0)))
        return 0

    machine.hook(FN_OPEN, on_open, 0)
    machine.hook(stub_a, on_fn_a, 3)
    machine.hook(stub_b, on_fn_b, 1)

    cases = fixed_cases() + gen_cases(args.count, args.seed)
    actuals = []
    for is_open, hwnd, mode, open_ret, cfg_flag in cases:
        state["events"].clear()
        state["open_ret"] = open_ret
        machine.w32(G_IS_OPEN, is_open)
        machine.w32(cfg_buf + 0x10, cfg_flag)
        eax = machine.call(FUNC, ecx=hwnd, edx=mode, limit=CALL_LIMIT)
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
