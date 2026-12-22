#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_00502360: Draw frontend label via FUN_00501c30 with optional widest-line + 8 padding.

    cd tools/emu && .venv/bin/python frontend_text_draw_padded.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 00502360
"""

import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_ECX, UC_X86_REG_EDX

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x00502360
WIDTH_FN = 0x00501840
DRAW_FN = 0x00501C30
CALL_LIMIT = 20000

CLAIMS = (
    "skip_width_when_flag_nonzero",
    "always_compute_width",
    "wrong_width_padding",
    "dont_swap_ecx_edx",
    "wrong_eax_arg",
    "swap_a0_a3",
)


def model(text, pos, a0, a1, flag, a3, width_ret, draw_ret, defect=None):
    events = []
    pad = 0
    want_w = True if defect == "always_compute_width" else (
        False if defect == "skip_width_when_flag_nonzero" else (flag != 0)
    )
    if want_w:
        events.append(("width", text))
        delta = 4 if defect == "wrong_width_padding" else 8
        pad = (width_ret + delta) & 0xFFFFFFFF
    c_ecx, c_edx = (text, pos) if defect == "dont_swap_ecx_edx" else (pos, text)
    c_eax = 0 if defect == "wrong_eax_arg" else a1
    s0, s3 = (a3, a0) if defect == "swap_a0_a3" else (a0, a3)
    events.append(("draw", c_ecx, c_edx, c_eax, s0, pad, flag, s3))
    return (draw_ret, tuple(events))


def fixed_cases():
    return [
        (0x1000, 0x2000, 10, 20, 0, 4, 50, 0x11),
        (0x1000, 0x2000, 10, 20, 1, 4, 50, 0x22),
        (0x3000, 0x4000, 30, 40, 2, 5, 0, 0x33),
        (0x5000, 0x6000, 7, 0, 0, 9, 120, 0x44),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    for _ in range(count):
        cases.append((
            rng.getrandbits(32),
            rng.getrandbits(32),
            rng.getrandbits(32),
            rng.getrandbits(32),
            rng.choice((0, 0, 1, 2)),
            rng.getrandbits(32),
            rng.randint(0, 1000),
            rng.getrandbits(32),
        ))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x502360)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    state = {"events": [], "width_ret": 0, "draw_ret": 0}

    def on_width(e):
        state["events"].append(("width", e.mu.reg_read(UC_X86_REG_EAX)))
        return state["width_ret"]

    def on_draw(e):
        state["events"].append((
            "draw",
            e.mu.reg_read(UC_X86_REG_ECX),
            e.mu.reg_read(UC_X86_REG_EDX),
            e.mu.reg_read(UC_X86_REG_EAX),
            e.arg(0),
            e.arg(1),
            e.arg(2),
            e.arg(3),
        ))
        return state["draw_ret"]

    machine.hook(WIDTH_FN, on_width, 0)
    machine.hook(DRAW_FN, on_draw, 4)

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for c in cases:
        text, pos, a0, a1, flag, a3, width_ret, draw_ret = c
        state["events"].clear()
        state["width_ret"] = width_ret
        state["draw_ret"] = draw_ret
        eax = machine.call(FUNC, a0, a1, flag, a3, ecx=text, edx=pos, limit=CALL_LIMIT)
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
