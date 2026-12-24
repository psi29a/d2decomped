#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_004fa160: Handle D2Win Ctrl+M music-toggle message.

    cd tools/emu && .venv/bin/python d2win_toggle_music_msg.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 004fa160
"""

import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x004FA160
G_ENABLED = 0x007D55E4
FN_CAN_TOGGLE = 0x00515060
FN_IS_ACTIVE = 0x00514D80
FN_DISABLE = 0x00514960
FN_ENABLE = 0x005148F0
FN_SET_STATE = 0x00514D90
CALL_LIMIT = 20000

CLAIMS = (
    "ignore_7d55e4_guard",
    "ignore_515060_guard",
    "invert_514d80_branch",
    "wrong_514d90_arg_on_nonzero",
    "wrong_msg18_value",
    "dont_clear_msg1c",
)


def fixed_cases():
    return [
        (0, 1, 1, 0xAAAA, 0xBBBB),
        (1, 0, 1, 0xAAAA, 0xBBBB),
        (1, 1, 1, 0xAAAA, 0xBBBB),
        (1, 1, 0, 0xAAAA, 0xBBBB),
        (2, 3, 0, 0, 9),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    return [
        (
            rng.choice((0, 1, 1, 2)),
            rng.choice((0, 1, 1)),
            rng.choice((0, 1)),
            rng.getrandbits(32),
            rng.getrandbits(32),
        )
        for _ in range(count)
    ]


def model(g_enabled, can_toggle, is_active, init_m18, init_m1c, defect=None):
    if defect != "ignore_7d55e4_guard" and g_enabled == 0:
        return ((), init_m18, init_m1c)
    if defect != "ignore_515060_guard" and can_toggle == 0:
        return (("515060",), init_m18, init_m1c)
    active = (is_active == 0) if defect == "invert_514d80_branch" else (is_active != 0)
    if active:
        st_arg = 1 if defect == "wrong_514d90_arg_on_nonzero" else 0
        calls = ("515060", "514d80", "514960", ("514d90", st_arg))
    else:
        calls = ("515060", "514d80", ("5148f0", 1), ("514d90", 1))
    m18 = 0 if defect == "wrong_msg18_value" else 1
    m1c = init_m1c if defect == "dont_clear_msg1c" else 0
    return (calls, m18, m1c)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x4FA160)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    msg = machine.alloc(0x40)
    calls = []
    st = {"can": 0, "act": 0}

    machine.hook(FN_CAN_TOGGLE, lambda e: calls.append("515060") or st["can"], 0)
    machine.hook(FN_IS_ACTIVE, lambda e: calls.append("514d80") or st["act"], 0)
    machine.hook(FN_DISABLE, lambda e: calls.append("514960") or 0, 0)
    machine.hook(FN_ENABLE, lambda e: calls.append(("5148f0", e.mu.reg_read(UC_X86_REG_ECX))) or 0, 0)
    machine.hook(FN_SET_STATE, lambda e: calls.append(("514d90", e.mu.reg_read(UC_X86_REG_ECX))) or 0, 0)

    cases = fixed_cases() + gen_cases(args.count, args.seed)
    actuals = []
    for g_enabled, can_toggle, is_active, init_m18, init_m1c in cases:
        calls.clear()
        st["can"] = can_toggle
        st["act"] = is_active
        machine.w32(G_ENABLED, g_enabled)
        machine.w32(msg + 0x18, init_m18)
        machine.w32(msg + 0x1C, init_m1c)
        machine.call(FUNC, msg, limit=CALL_LIMIT)
        actuals.append((tuple(calls), machine.r32(msg + 0x18), machine.r32(msg + 0x1C)))

    for idx, (c, act) in enumerate(zip(cases, actuals, strict=True)):
        exp = model(*c)
        assert act == exp, f"case {idx} mismatch: actual={act} expected={exp}"

    print(f"OK: {len(cases)} cases")
    if args.mutation_check:
        for defect in CLAIMS:
            caught = any(
                act != model(*c, defect=defect)
                for c, act in zip(cases, actuals, strict=True)
            )
            assert caught, f"mutation not caught: {defect}"
        print(f"MUTATION-CHECK OK: {len(CLAIMS)}/{len(CLAIMS)} caught")


if __name__ == "__main__":
    main()
