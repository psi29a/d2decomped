#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_00489e00: Open panel 0x19 and reset panel/mouse globals when open succeeds.

    cd tools/emu && .venv/bin/python panel_19_open_reset.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 00489e00
"""

import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x00489E00
PANEL_OPEN = 0x00455F20
UNIT_EACH = 0x004649D0
MOUSE_RESET = 0x0044DA40
CB_ADDR = 0x00489DA0
GLOBALS = (0x007BCC50, 0x007BCBF0, 0x007BCE30, 0x007BCE34, 0x007BCE38, 0x007BCE3C)
CALL_LIMIT = 20000

CLAIMS = (
    "wrong_panel_id",
    "ignore_open_zero",
    "wrong_cb_addr",
    "wrong_7bcbf0_val",
    "skip_mouse_reset",
    "skip_zero_last_global",
)


def model(open_ret, init_vals, defect=None):
    pid = 0x18 if defect == "wrong_panel_id" else 0x19
    events = [("open", pid, 0, 0)]
    if open_ret == 0 and defect != "ignore_open_zero":
        return (tuple(init_vals), tuple(events))
    cb = CB_ADDR + 1 if defect == "wrong_cb_addr" else CB_ADDR
    events.append(("each", cb))
    if defect != "skip_mouse_reset":
        events.append(("mouse",))
    v_bf0 = 0xB if defect == "wrong_7bcbf0_val" else 0xC
    v_last = init_vals[5] if defect == "skip_zero_last_global" else 0
    return ((0, v_bf0, 0, 0, 0, v_last), tuple(events))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x489E00)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    state = {"events": [], "open_ret": 0}

    def on_open(e):
        state["events"].append(("open", e.mu.reg_read(UC_X86_REG_ECX), e.mu.reg_read(UC_X86_REG_EDX), e.arg(0)))
        return state["open_ret"]

    def on_each(e):
        state["events"].append(("each", e.mu.reg_read(UC_X86_REG_ECX)))
        return 0

    def on_mouse(e):
        state["events"].append(("mouse",))
        return 0

    machine.hook(PANEL_OPEN, on_open, 1)
    machine.hook(UNIT_EACH, on_each, 0)
    machine.hook(MOUSE_RESET, on_mouse, 0)

    rng = random.Random(args.seed)
    cases = [
        (0, (1, 2, 3, 4, 5, 6)),
        (1, (1, 2, 3, 4, 5, 6)),
        (0xFFFFFFFF, (0xAA, 0xBB, 0xCC, 0xDD, 0xEE, 0xFF)),
    ]
    for _ in range(args.count):
        oret = rng.choice((0, 0, 1, 2, rng.getrandbits(32)))
        cases.append((oret, tuple(rng.getrandbits(32) for _ in range(6))))

    actuals = []
    for oret, ivals in cases:
        for a, v in zip(GLOBALS, ivals, strict=True):
            machine.w32(a, v)
        state["events"].clear()
        state["open_ret"] = oret
        machine.call(FUNC, limit=CALL_LIMIT)
        actuals.append((tuple(machine.r32(a) for a in GLOBALS), tuple(state["events"])))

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
