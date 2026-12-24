#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_0043fbd0: Close chat dialogs, raise four buttons in order, clear DAT_0077bbe4.

    cd tools/emu && .venv/bin/python chatdlg_reset_buttons.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 0043fbd0
"""

import argparse
import hashlib
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x0043FBD0
CLOSE_ALL = 0x0043F8C0
BTN_SET = 0x005009A0
BTN_70 = 0x0077B070
BTN_74 = 0x0077B074
BTN_78 = 0x0077B078
BTN_7C = 0x0077B07C
FLAG_BBE4 = 0x0077BBE4
CALL_LIMIT = 20000

CLAIMS = (
    "skip_close_all",
    "swap_first_two_buttons",
    "skip_fourth_button",
    "nonzero_button_state",
    "skip_clear_flag",
    "close_all_last",
)


def model(b70, b74, b78, b7c, init_flag, defect=None):
    events = []
    if defect not in ("skip_close_all", "close_all_last"):
        events.append(("close_all",))
    st = 1 if defect == "nonzero_button_state" else 0
    order = [b70, b74, b78, b7c] if defect == "swap_first_two_buttons" else [b74, b70, b78, b7c]
    if defect == "skip_fourth_button":
        order = order[:3]
    for b in order:
        events.append(("btn", b, st))
    if defect == "close_all_last":
        events.append(("close_all",))
    flag = init_flag if defect == "skip_clear_flag" else 0
    return (tuple(events), flag)


def fixed_cases():
    return [
        (0x100, 0x200, 0x300, 0x400, 1),
        (0x111, 0x222, 0x333, 0x444, 0xDEAD),
        (0, 0x10, 0x20, 0x30, 0),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    for _ in range(count):
        cases.append((
            rng.randint(1, 0xFFFF),
            rng.randint(1, 0xFFFF),
            rng.randint(1, 0xFFFF),
            rng.randint(1, 0xFFFF),
            rng.randint(0, 0xFFFF),
        ))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x43FBD0)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    events = []
    machine.hook(CLOSE_ALL, lambda e: (events.append(("close_all",)), 0)[1], 0)
    machine.hook(
        BTN_SET,
        lambda e: (events.append(("btn", e.mu.reg_read(UC_X86_REG_ECX), e.mu.reg_read(UC_X86_REG_EDX))), 0)[1],
        0,
    )

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for b70, b74, b78, b7c, init_flag in cases:
        machine.w32(BTN_70, b70)
        machine.w32(BTN_74, b74)
        machine.w32(BTN_78, b78)
        machine.w32(BTN_7C, b7c)
        machine.w32(FLAG_BBE4, init_flag)
        events.clear()
        machine.call(FUNC, limit=CALL_LIMIT)
        actuals.append((tuple(events), machine.r32(FLAG_BBE4)))

    for idx, (c, act) in enumerate(zip(cases, actuals, strict=True)):
        exp = model(*c)
        assert act == exp, f"case {idx} mismatch: actual={act} expected={exp}"

    if args.mutation_check:
        for defect in CLAIMS:
            caught = any(act != model(*c, defect=defect) for c, act in zip(cases, actuals, strict=True))
            assert caught, f"mutation not caught: {defect}"

    print(
        f"OK: {len(cases)} cases, {len(CLAIMS)} mutations"
        if args.mutation_check
        else f"OK: {len(cases)} cases"
    )


if __name__ == "__main__":
    main()
