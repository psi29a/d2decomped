#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_0047d130: Save Perspective option to registry, call renderer_set_perspective, and refresh viewport via FUN_00476000.

    cd tools/emu && .venv/bin/python perspective_option_apply.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 0047d130
"""

import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x0047D130
REG_SAVE = 0x004150E0
SET_PERSP = 0x004F51E0
VIEW_REFRESH = 0x00476000
STR_DIABLO = 0x006CC8B8
STR_PERSP = 0x006D73C8
G_ECX = 0x007A0640
G_A = 0x007A5220
G_B = 0x007A521C
CALL_LIMIT = 20000

CLAIMS = (
    "wrong_reg_key",
    "skip_reg_save",
    "skip_set_persp",
    "swap_view_globals",
    "nonzero_edx",
    "skip_view_refresh",
)


def model(val, g_ecx, g_a, g_b, defect=None):
    events = []
    if defect != "skip_reg_save":
        key = STR_DIABLO if defect == "wrong_reg_key" else STR_PERSP
        events.append(("reg", STR_DIABLO, key, 0, val))
    if defect != "skip_set_persp":
        events.append(("persp", val))
    if defect != "skip_view_refresh":
        edx = 1 if defect == "nonzero_edx" else 0
        a1, a2 = (g_b, g_a) if defect == "swap_view_globals" else (g_a, g_b)
        events.append(("view", g_ecx, edx, 0, a1, a2))
    return tuple(events)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x47D130)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    ctx = machine.alloc(0x200)
    state = {"events": []}

    def on_reg(e):
        state["events"].append(("reg", e.arg(0), e.arg(1), e.arg(2), e.arg(3)))
        return 1

    def on_persp(e):
        state["events"].append(("persp", e.arg(0)))
        return 0

    def on_view(e):
        state["events"].append((
            "view",
            e.mu.reg_read(UC_X86_REG_ECX),
            e.mu.reg_read(UC_X86_REG_EDX),
            e.arg(0),
            e.arg(1),
            e.arg(2),
        ))
        return 0

    machine.hook(REG_SAVE, on_reg, 4)
    machine.hook(SET_PERSP, on_persp, 1)
    machine.hook(VIEW_REFRESH, on_view, 3)

    rng = random.Random(args.seed)
    cases = [
        (0, 0x100, 0x200, 0x300),
        (1, 0x400, 0x500, 0x600),
        (0xFFFFFFFF, 0x11, 0x22, 0x33),
    ]
    for _ in range(args.count):
        cases.append((rng.getrandbits(32), rng.getrandbits(32), rng.getrandbits(32), rng.getrandbits(32)))

    actuals = []
    for val, g_ecx, g_a, g_b in cases:
        machine.w32(ctx + 0x124, val)
        machine.w32(G_ECX, g_ecx)
        machine.w32(G_A, g_a)
        machine.w32(G_B, g_b)
        state["events"].clear()
        machine.call(FUNC, ecx=ctx, limit=CALL_LIMIT)
        actuals.append(tuple(state["events"]))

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
