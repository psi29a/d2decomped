#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_004e7610: Format fixed-point range (+%d.%d-%d.%d or %d.%d-%d.%d) and call utf8_to_units.

    cd tools/emu && .venv/bin/python format_fixed_range_wide.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 004e7610
"""

import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x004E7610
UTF8_TO_UNITS = 0x00526320
CALL_LIMIT = 50000

CLAIMS = (
    "invert_plus_flag",
    "always_plus",
    "swap_first_two_args",
    "swap_last_two_args",
    "wrong_max_len",
    "skip_utf8_call",
)


def s32(v):
    v &= 0xFFFFFFFF
    return v - 0x100000000 if v >= 0x80000000 else v


def model(out_buf, show_plus, a1, a2, a3, a4, defect=None):
    if defect == "skip_utf8_call":
        return ()
    v1, v2, v3, v4 = s32(a1), s32(a2), s32(a3), s32(a4)
    if defect == "swap_first_two_args":
        v1, v2 = v2, v1
    elif defect == "swap_last_two_args":
        v3, v4 = v4, v3
    if defect == "invert_plus_flag":
        plus = show_plus == 0
    elif defect == "always_plus":
        plus = True
    else:
        plus = show_plus != 0
    prefix = "+" if plus else ""
    text = f"{prefix}{v1}.{v2}-{v3}.{v4}"
    max_len = 0x10 if defect == "wrong_max_len" else 0x20
    return (("utf8", out_buf & 0xFFFFFFFF, text, max_len),)


def fixed_cases():
    return [
        (0x1000, 0, 1, 2, 3, 4),
        (0x2000, 1, 10, 5, 20, 7),
        (0x3000, 0, -5, 0, 12, 9),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    for _ in range(count):
        cases.append((
            rng.getrandbits(32),
            rng.choice((0, 1, 2)),
            rng.randint(-999, 999),
            rng.randint(0, 99),
            rng.randint(-999, 999),
            rng.randint(0, 99),
        ))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x4E7610)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    events = []

    def h_utf8(e):
        out_p = e.mu.reg_read(UC_X86_REG_ECX) & 0xFFFFFFFF
        src_p = e.mu.reg_read(UC_X86_REG_EDX) & 0xFFFFFFFF
        events.append(("utf8", out_p, e.cstr(src_p), e.arg(0)))
        return 0

    machine.hook(UTF8_TO_UNITS, h_utf8, 1)

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for out_buf, show_plus, a1, a2, a3, a4 in cases:
        events.clear()
        machine.call(
            FUNC,
            out_buf,
            show_plus,
            regs={
                "esi": a1 & 0xFFFFFFFF,
                "edx": a2 & 0xFFFFFFFF,
                "ecx": a3 & 0xFFFFFFFF,
                "eax": a4 & 0xFFFFFFFF,
            },
            limit=CALL_LIMIT,
        )
        actuals.append(tuple(events))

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
