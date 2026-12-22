#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_00487ba0: Direct shop-click dispatch wrapper around FUN_004b3870.

    cd tools/emu && .venv/bin/python shop_click_direct_dispatch.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 00487ba0
"""

import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x00487BA0
SHOP_CLICK = 0x004B3870
CURSOR_RESET = 0x00468070
G_PANEL_MODE = 0x007BCBF0
CALL_LIMIT = 20000

CLAIMS = (
    "skip_edx_zero_guard",
    "wrong_repair_all_arg",
    "swap_stack_a1_a2",
    "skip_shop_click_zero_check",
    "always_write_mode_5",
    "skip_cursor_reset_call",
)


def model(
    edx_in,
    eax_in,
    ecx_in,
    esi_in,
    a0,
    a1,
    a2,
    shop_ret,
    reset_ret,
    init_mode,
    defect=None,
):
    events = []
    mode = init_mode
    if edx_in == 0 and defect != "skip_edx_zero_guard":
        return (eax_in, mode, tuple(events))
    s_a1, s_a2 = (a2, a1) if defect == "swap_stack_a1_a2" else (a1, a2)
    repair_all = 1 if defect == "wrong_repair_all_arg" else 0
    events.append(("shop_click", a0, edx_in, s_a1, s_a2, ecx_in, eax_in, esi_in, repair_all))
    if shop_ret == 0 and defect != "skip_shop_click_zero_check":
        return (0, mode, tuple(events))
    if esi_in == 0 or defect == "always_write_mode_5":
        mode = 5
    if defect == "skip_cursor_reset_call":
        return (shop_ret, mode, tuple(events))
    events.append(("cursor_reset", 0))
    return (reset_ret, mode, tuple(events))


def fixed_cases():
    return [
        (0, 0x1234, 0x11, 0, 0xA0, 0xA1, 0xA2, 1, 0x77, 9),
        (1, 0x2222, 0x33, 0, 0xB0, 0xB1, 0xB2, 0, 0x88, 9),
        (1, 0x2222, 0x33, 0, 0xC0, 0xC1, 0xC2, 1, 0x99, 9),
        (1, 0x2222, 0x33, 1, 0xD0, 0xD1, 0xD2, 1, 0xAA, 9),
        (2, 0x4444, 0x55, 7, 0xE0, 0xE1, 0xE2, 3, 0xBB, 2),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    for _ in range(count):
        cases.append((
            rng.choice((0, 1, 2, rng.getrandbits(32))),
            rng.getrandbits(32),
            rng.getrandbits(32),
            rng.choice((0, 0, 1, 2)),
            rng.getrandbits(32),
            rng.getrandbits(32),
            rng.getrandbits(32),
            rng.choice((0, 1, 2)),
            rng.getrandbits(32),
            rng.choice((0, 1, 5, 9)),
        ))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x487BA0)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    state = {"events": [], "shop_ret": 0, "reset_ret": 0}

    def on_shop_click(e):
        state["events"].append((
            "shop_click",
            e.mu.reg_read(UC_X86_REG_ECX),
            e.mu.reg_read(UC_X86_REG_EDX),
            e.arg(0),
            e.arg(1),
            e.arg(2),
            e.arg(3),
            e.arg(4),
            e.arg(5),
        ))
        return state["shop_ret"]

    def on_cursor_reset(e):
        state["events"].append(("cursor_reset", e.mu.reg_read(UC_X86_REG_ECX)))
        return state["reset_ret"]

    machine.hook(SHOP_CLICK, on_shop_click, 6)
    machine.hook(CURSOR_RESET, on_cursor_reset, 0)

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for c in cases:
        edx_in, eax_in, ecx_in, esi_in, a0, a1, a2, shop_ret, reset_ret, init_mode = c
        machine.w32(G_PANEL_MODE, init_mode)
        state["events"].clear()
        state["shop_ret"] = shop_ret
        state["reset_ret"] = reset_ret
        eax = machine.call(
            FUNC,
            a0,
            a1,
            a2,
            ecx=ecx_in,
            edx=edx_in,
            regs={"eax": eax_in, "esi": esi_in},
            limit=CALL_LIMIT,
        )
        actuals.append((eax & 0xFFFFFFFF, machine.r32(G_PANEL_MODE), tuple(state["events"])))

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
