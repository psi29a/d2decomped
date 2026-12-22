#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_0059f8a0: Initialize missile data, clear flags 0x0a, set unit mode, drop list head, and call FUN_00541650.

    cd tools/emu && .venv/bin/python missile_unit_reset_mode.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 0059f8a0
"""

import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x0059F8A0
MISSILE_ALLOC = 0x0064A100
LIST_DROP = 0x00540F30
FN_POST = 0x00541650
CALL_LIMIT = 20000

CLAIMS = (
    "wrong_flag_mask",
    "skip_mode_store",
    "skip_alloc",
    "skip_drop",
    "skip_post",
    "swap_drop_post",
)


def model(game, unit_ptr, init_flags, init_mode, new_mode, defect=None):
    if unit_ptr == 0:
        return (init_flags, init_mode, ())
    mask = 0xFFFFFFF7 if defect == "wrong_flag_mask" else 0xFFFFFFF5
    flags = init_flags & mask
    mode = init_mode if defect == "skip_mode_store" else (new_mode & 0xFFFFFFFF)
    events = []
    if defect != "skip_alloc":
        events.append(("alloc", unit_ptr))
    drop_ev = ("drop", game, unit_ptr)
    post_ev = ("post", game, unit_ptr, 0, 0, 0)
    if defect == "swap_drop_post":
        events.extend((post_ev, drop_ev))
    else:
        if defect != "skip_drop":
            events.append(drop_ev)
        if defect != "skip_post":
            events.append(post_ev)
    return (flags, mode, tuple(events))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x59F8A0)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    unit_buf = machine.alloc(0x100)
    state = {"events": []}

    def on_alloc(e):
        state["events"].append(("alloc", e.arg(0)))
        return 0

    def on_drop(e):
        state["events"].append(("drop", e.mu.reg_read(UC_X86_REG_ECX), e.mu.reg_read(UC_X86_REG_EDX)))
        return 0

    def on_post(e):
        state["events"].append((
            "post",
            e.mu.reg_read(UC_X86_REG_ECX),
            e.mu.reg_read(UC_X86_REG_EDX),
            e.arg(0),
            e.arg(1),
            e.arg(2),
        ))
        return 0

    machine.hook(MISSILE_ALLOC, on_alloc, 1)
    machine.hook(LIST_DROP, on_drop, 0)
    machine.hook(FN_POST, on_post, 3)

    rng = random.Random(args.seed)
    cases = [
        (0x1111, 0, 0xFFFFFFFF, 0x55, 0x77),
        (0x2222, unit_buf, 0xFFFFFFFF, 0x11, 0x22),
        (0x3333, unit_buf, 0x0000000A, 0x33, 0x00),
        (0x4444, unit_buf, 0x00000005, 0x44, 0x99),
    ]
    for _ in range(args.count):
        use_unit = unit_buf if rng.random() < 0.85 else 0
        cases.append((rng.getrandbits(32), use_unit, rng.getrandbits(32), rng.getrandbits(32), rng.getrandbits(32)))

    actuals = []
    for game, uptr, iflags, imode, nmode in cases:
        machine.w32(unit_buf + 0xC4, iflags)
        machine.w32(unit_buf + 0x0C, imode)
        state["events"].clear()
        machine.call(FUNC, nmode, ecx=game, edx=uptr, limit=CALL_LIMIT)
        actuals.append((machine.r32(unit_buf + 0xC4), machine.r32(unit_buf + 0x0C), tuple(state["events"])))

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
