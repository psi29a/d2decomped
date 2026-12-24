#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_00436cf0: Enable email registration REGISTER button when either editbox has text.

    cd tools/emu && .venv/bin/python email_reg_update_button.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 00436cf0
"""

import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x00436CF0
G_BOX1 = 0x007799CC
G_BOX2 = 0x007799D0
G_BTN = 0x007799D4
EDITBOX_TEXT = 0x004FDD90
WIDE_LENGTH = 0x00526800
BTN_SET_ENABLED = 0x004F96F0
CALL_LIMIT = 20000

CLAIMS = (
    "use_and_instead_of_or",
    "ignore_box1",
    "ignore_box2",
    "unsigned_nonzero",
    "invert_enable",
    "swap_box_globals",
)


def s32(v):
    v &= 0xFFFFFFFF
    return v - 0x100000000 if v >= 0x80000000 else v


def model(box1, box2, btn, len1, len2, defect=None):
    if defect == "swap_box_globals":
        events = (("text", box2), ("text", box1), ("len", box2 ^ 0x100), ("len", box1 ^ 0x100))
    else:
        events = (("text", box1), ("text", box2), ("len", box1 ^ 0x100), ("len", box2 ^ 0x100))

    if defect == "unsigned_nonzero":
        b1 = 1 if (len1 & 0xFFFFFFFF) != 0 else 0
        b2 = 1 if (len2 & 0xFFFFFFFF) != 0 else 0
    else:
        b1 = 1 if s32(len1) > 0 else 0
        b2 = 1 if s32(len2) > 0 else 0

    if defect == "use_and_instead_of_or":
        en = b1 & b2
    elif defect == "ignore_box1":
        en = b2
    elif defect == "ignore_box2":
        en = b1
    else:
        en = b1 | b2

    if defect == "invert_enable":
        en ^= 1

    return (btn, en), events


def fixed_cases():
    return [
        (0x1100, 0x2200, 0x3300, 0, 0),
        (0x1100, 0x2200, 0x3300, 1, 0),
        (0x1100, 0x2200, 0x3300, 0, 5),
        (0x1100, 0x2200, 0x3300, 3, 4),
        (0x1100, 0x2200, 0x3300, -1, 0),
        (0x1100, 0x2200, 0x3300, 0, -2),
        (0x1100, 0x2200, 0x3300, -1, -1),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    for _ in range(count):
        box1 = rng.randint(0x1000, 0x7FFF0000) & ~0xF
        box2 = (box1 + 0x1000) & 0x7FFFFFF0
        btn = rng.randint(0x1000, 0x7FFF0000) & ~0xF
        len1 = rng.choice((-3, -1, 0, 0, 1, 10, 0x7FFFFFFF))
        len2 = rng.choice((-3, -1, 0, 0, 1, 10, 0x7FFFFFFF))
        cases.append((box1, box2, btn, len1, len2))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x436CF0)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    state = {"lens": {}, "events": [], "btn_call": None}

    def hook_text(e):
        ecx = e.mu.reg_read(UC_X86_REG_ECX)
        state["events"].append(("text", ecx))
        return ecx ^ 0x100

    def hook_len(e):
        ecx = e.mu.reg_read(UC_X86_REG_ECX)
        state["events"].append(("len", ecx))
        return state["lens"][ecx] & 0xFFFFFFFF

    def hook_btn(e):
        ecx = e.mu.reg_read(UC_X86_REG_ECX)
        edx = e.mu.reg_read(UC_X86_REG_EDX)
        state["btn_call"] = (ecx, edx)
        return 0

    machine.hook(EDITBOX_TEXT, hook_text, 0)
    machine.hook(WIDE_LENGTH, hook_len, 0)
    machine.hook(BTN_SET_ENABLED, hook_btn, 0)

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for box1, box2, btn, len1, len2 in cases:
        machine.w32(G_BOX1, box1)
        machine.w32(G_BOX2, box2)
        machine.w32(G_BTN, btn)
        state["lens"] = {box1 ^ 0x100: len1, box2 ^ 0x100: len2}
        state["events"].clear()
        state["btn_call"] = None
        machine.call(FUNC, limit=CALL_LIMIT)
        actuals.append((state["btn_call"], tuple(state["events"])))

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
