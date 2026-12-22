#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_0043ea20: Free all stacked chat dialog modal controls and reset state.

    cd tools/emu && .venv/bin/python chatdlg_clear_modal_stack.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 0043ea20
"""

import argparse
import hashlib
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x0043EA20
G_STACK_BASE = 0x0077ADA8
G_STACK_CNT = 0x0077BBE8
G_FOCUS_CTRL = 0x0077B080
G_TICK = 0x0077BBF0
FN_FREE_CTRL = 0x004F95C0
FN_SET_FOCUS = 0x004FA450
CALL_LIMIT = 20000

CLAIMS = (
    "off_by_one_loop_count",
    "wrong_entry_stride",
    "skip_clear_count",
    "skip_clear_tick",
    "skip_focus_call",
    "treat_negative_count_as_loop",
)


def s32(v):
    v &= 0xFFFFFFFF
    return v - 0x100000000 if (v & 0x80000000) else v


def fixed_cases():
    return [
        (0, 0x1111, 0x9999),
        (-1, 0x2222, 0x8888),
        (1, 0x3333, 0x7777),
        (4, 0x4444, 0x6666),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    return [
        (
            rng.choice((-2, -1, 0, 1, 2, 3, 5, 8)),
            rng.getrandbits(32),
            rng.randint(1, 0xFFFFFF),
        )
        for _ in range(count)
    ]


def model(cnt, focus_ctrl, init_tick, defect=None):
    c = s32(cnt)
    events = []
    if c > 0 or (defect == "treat_negative_count_as_loop" and c < 0):
        n = 1 if (defect == "treat_negative_count_as_loop" and c < 0) else c
        if defect == "off_by_one_loop_count":
            n = max(0, n - 1)
        stride = 8 if defect == "wrong_entry_stride" else 4
        for i in range(n):
            events.append(("free", G_STACK_BASE + i * stride))
    out_cnt = (cnt & 0xFFFFFFFF) if defect == "skip_clear_count" else 0
    if defect != "skip_focus_call":
        events.append(("focus", focus_ctrl))
    out_tick = init_tick if defect == "skip_clear_tick" else 0
    return (out_cnt, out_tick, tuple(events))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x43EA20)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    state = {"events": []}

    def on_free(e):
        state["events"].append(("free", e.arg(0)))
        return 0

    def on_focus(e):
        state["events"].append(("focus", e.arg(0)))
        return 0

    machine.hook(FN_FREE_CTRL, on_free, 1)
    machine.hook(FN_SET_FOCUS, on_focus, 1)

    cases = fixed_cases() + gen_cases(args.count, args.seed)
    actuals = []
    for cnt, focus_ctrl, init_tick in cases:
        state["events"] = []
        machine.w32(G_STACK_CNT, cnt & 0xFFFFFFFF)
        machine.w32(G_FOCUS_CTRL, focus_ctrl)
        machine.w32(G_TICK, init_tick)
        machine.call(FUNC, limit=CALL_LIMIT)
        act = (machine.r32(G_STACK_CNT), machine.r32(G_TICK), tuple(state["events"]))
        actuals.append(act)
        exp = model(cnt, focus_ctrl, init_tick)
        assert act == exp, f"mismatch {(cnt, focus_ctrl)}: got {act}, exp {exp}"

    if args.mutation_check:
        for claim in CLAIMS:
            caught = any(
                model(*c, defect=claim) != act
                for c, act in zip(cases, actuals)
            )
            assert caught, f"mutation not caught: {claim}"
        print(f"OK {len(cases)} cases, {len(CLAIMS)}/{len(CLAIMS)} mutations caught")
    else:
        print(f"OK {len(cases)} cases")


if __name__ == "__main__":
    main()
