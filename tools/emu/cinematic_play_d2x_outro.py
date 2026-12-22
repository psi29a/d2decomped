#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_00434560: Play D2X outro cinematic after closing expansion MPQs and reopening archives.

    cd tools/emu && .venv/bin/python cinematic_play_d2x_outro.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 00434560
"""

import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EBX, UC_X86_REG_ECX, UC_X86_REG_EDX

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x00434560
CLOSE_EXP = 0x004FAD70
OPEN_ARCH = 0x004FAEC0
CINE_PLAY = 0x00431870
G_7795D4 = 0x007795D4
CB_ECX = 0x00434220
CB_EDX = 0x004342E0
STR_FMT = 0x006D4C40
CALL_LIMIT = 20000

CLAIMS = (
    "skip_close_exp",
    "no_retry_on_zero",
    "always_retry",
    "swap_open_callbacks",
    "wrong_fmt_ptr",
    "wrong_return",
)


def model(arg, gval, first_open_ret, defect=None):
    events = []
    if defect != "skip_close_exp":
        events.append(("close_exp",))
    c, d = (CB_EDX, CB_ECX) if defect == "swap_open_callbacks" else (CB_ECX, CB_EDX)
    events.append(("open", c, d, 0, gval))
    do_retry = (
        True
        if defect == "always_retry"
        else (False if defect == "no_retry_on_zero" else first_open_ret == 0)
    )
    if do_retry:
        events.append(("open", c, d, 0, gval))
    fmt = STR_FMT + 1 if defect == "wrong_fmt_ptr" else STR_FMT
    events.append(("play", fmt, arg))
    ret = 0 if defect == "wrong_return" else 1
    return (ret, tuple(events))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x434560)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    state = {"events": [], "first_ret": 1, "open_n": 0}

    def on_close(e):
        state["events"].append(("close_exp",))
        return 0

    def on_open(e):
        state["events"].append((
            "open",
            e.mu.reg_read(UC_X86_REG_ECX),
            e.mu.reg_read(UC_X86_REG_EDX),
            e.arg(0),
            e.arg(1),
        ))
        n = state["open_n"]
        state["open_n"] += 1
        return state["first_ret"] if n == 0 else 1

    def on_play(e):
        state["events"].append(("play", e.mu.reg_read(UC_X86_REG_EBX), e.arg(0)))
        return 0

    machine.hook(CLOSE_EXP, on_close, 0)
    machine.hook(OPEN_ARCH, on_open, 2)
    machine.hook(CINE_PLAY, on_play, 1)

    rng = random.Random(args.seed)
    cases = [
        (0x1111, 0x2222, 0),
        (0x3333, 0x4444, 1),
        (0, 0, 0),
        (0xDEAD, 0xBEEF, 5),
    ]
    for _ in range(args.count):
        cases.append((rng.getrandbits(32), rng.getrandbits(32), rng.choice((0, 0, 1, 2))))

    actuals = []
    for arg, gval, fret in cases:
        machine.w32(G_7795D4, gval)
        state["events"].clear()
        state["first_ret"] = fret
        state["open_n"] = 0
        eax = machine.call(FUNC, arg, limit=CALL_LIMIT)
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
