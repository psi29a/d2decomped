#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_00468170: Unregister lobby window handler, clear global flag, and release 7 lobby slots.

    cd tools/emu && .venv/bin/python net_lobby_cleanup_slots.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 00468170
"""

import argparse
import hashlib
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x00468170
FN_GET_HWND = 0x004F59A0
FN_UNREG = 0x00451E10
FN_RELEASE_SLOT = 0x00478A00
TAG_STR = 0x00711FEC
DAT_FLAG = 0x007A6B08
SLOTS_BASE = 0x007A6AC0
NUM_SLOTS = 7
CALL_LIMIT = 20000

CLAIMS = (
    "wrong_hwnd_arg",
    "wrong_tag_edx",
    "wrong_stack_arg3",
    "skip_flag_clear",
    "skip_last_slot",
    "call_on_zero_slot",
)


def model(hwnd, init_flag, slots, defect=None):
    calls = [("get_hwnd",)]
    h_arg = (hwnd ^ 1) if defect == "wrong_hwnd_arg" else (hwnd & 0xFFFFFFFF)
    t_arg = (TAG_STR + 4) if defect == "wrong_tag_edx" else TAG_STR
    s_arg = 2 if defect == "wrong_stack_arg3" else 3
    calls.append(("unreg", h_arg, t_arg, s_arg))

    out_flag = (init_flag & 0xFFFFFFFF) if defect == "skip_flag_clear" else 0
    out_slots = list(slots)
    limit = (NUM_SLOTS - 1) if defect == "skip_last_slot" else NUM_SLOTS
    for i in range(limit):
        val = out_slots[i] & 0xFFFFFFFF
        if val != 0 or defect == "call_on_zero_slot":
            calls.append(("release", val))
            out_slots[i] = 0
    return (out_flag, tuple(out_slots), tuple(calls))


def fixed_cases():
    return [
        (0x00010020, 1, (0, 0, 0, 0, 0, 0, 0)),
        (0x00020040, 0xDEADBEEF, (0x11, 0, 0x33, 0, 0x55, 0, 0x77)),
        (0x00030060, 0, (0, 0, 0, 0, 0, 0, 0x9999)),
        (0x00040080, 7, (1, 2, 3, 4, 5, 6, 7)),
        (0x00000000, 0xFFFFFFFF, (0xAAAA, 0xBBBB, 0, 0, 0, 0, 0)),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    for _ in range(count):
        hwnd = rng.getrandbits(32)
        flag = rng.getrandbits(32)
        slots = tuple(0 if rng.random() < 0.4 else rng.getrandbits(32) for _ in range(NUM_SLOTS))
        cases.append((hwnd, flag, slots))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x468170)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    state = {"hwnd": 0}
    log = []

    def h_get_hwnd(e):
        log.append(("get_hwnd",))
        return state["hwnd"]

    def h_unreg(e):
        ecx = e.mu.reg_read(emu.UC_X86_REG_ECX) & 0xFFFFFFFF
        edx = e.mu.reg_read(emu.UC_X86_REG_EDX) & 0xFFFFFFFF
        log.append(("unreg", ecx, edx, e.arg(0)))
        return 0

    def h_release(e):
        ecx = e.mu.reg_read(emu.UC_X86_REG_ECX) & 0xFFFFFFFF
        log.append(("release", ecx))
        return 0

    machine.hook(FN_GET_HWND, h_get_hwnd, 0)
    machine.hook(FN_UNREG, h_unreg, 1)
    machine.hook(FN_RELEASE_SLOT, h_release, 0)

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for hwnd, init_flag, slots in cases:
        log.clear()
        state["hwnd"] = hwnd & 0xFFFFFFFF
        machine.w32(DAT_FLAG, init_flag & 0xFFFFFFFF)
        for i, v in enumerate(slots):
            machine.w32(SLOTS_BASE + 4 * i, v & 0xFFFFFFFF)
        machine.call(FUNC, limit=CALL_LIMIT)
        out_flag = machine.r32(DAT_FLAG)
        out_slots = tuple(machine.r32(SLOTS_BASE + 4 * i) for i in range(NUM_SLOTS))
        actuals.append((out_flag, out_slots, tuple(log)))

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
