#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_0052c0a0: Store checked server callback in DAT_00883d38 with two fatal asserts.

    cd tools/emu && .venv/bin/python net_server_set_callback_checked.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 0052c0a0
"""

import argparse
import hashlib
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x0052C0A0
ASSERT_CALLER = 0x00408090
ASSERT_LOG = 0x00408A60
EXIT_FN = 0x00681E09
DAT_SERVER_CB = 0x00883D38
STR_ASSERT_TAG = 0x006CC837
LINE_CB_NULL = 0x15B
LINE_GUARD_NULL = 0x15D
CALL_LIMIT = 20000

CLAIMS = (
    "no_cb_null_assert",
    "wrong_cb_assert_line",
    "no_guard_null_assert",
    "wrong_guard_assert_line",
    "skip_store_before_guard_assert",
    "skip_store_on_valid",
)


def fixed_cases():
    return [
        (0, 1, 0xAAAA),
        (0, 0, 0xBBBB),
        (0x1234, 0, 0xCCCC),
        (0x5678, 1, 0xDDDD),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    out = []
    for _ in range(count):
        cb = 0 if rng.random() < 0.25 else (rng.getrandbits(32) | 1)
        guard = 0 if rng.random() < 0.25 else (rng.getrandbits(32) | 1)
        init_val = rng.getrandbits(32)
        out.append((cb, guard, init_val))
    return out


def model(cb, guard, init_val, defect=None):
    if cb == 0 and defect != "no_cb_null_assert":
        line = (LINE_CB_NULL + 1) if defect == "wrong_cb_assert_line" else LINE_CB_NULL
        return (
            True,
            init_val & 0xFFFFFFFF,
            (("assert_log", STR_ASSERT_TAG, 0xBEEF1234, line), ("exit", 0xFFFFFFFF)),
        )
    if guard == 0 and defect != "no_guard_null_assert":
        stored = (init_val & 0xFFFFFFFF) if defect == "skip_store_before_guard_assert" else (cb & 0xFFFFFFFF)
        line = (LINE_GUARD_NULL + 1) if defect == "wrong_guard_assert_line" else LINE_GUARD_NULL
        return (
            True,
            stored,
            (("assert_log", STR_ASSERT_TAG, 0xBEEF1234, line), ("exit", 0xFFFFFFFF)),
        )
    stored = (init_val & 0xFFFFFFFF) if defect == "skip_store_on_valid" else (cb & 0xFFFFFFFF)
    return (False, stored, ())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x52C0A0)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    state = {"events": [], "exited": False}

    def on_caller(e):
        return 0xBEEF1234

    def on_log(e):
        state["events"].append(("assert_log", e.arg(0), e.arg(1), e.arg(2)))
        return 0

    def on_exit(e):
        state["events"].append(("exit", e.arg(0)))
        state["exited"] = True
        e.mu.emu_stop()
        return 0

    machine.hook(ASSERT_CALLER, on_caller, 0)
    machine.hook(ASSERT_LOG, on_log, 0)
    machine.hook(EXIT_FN, on_exit, 0)

    cases = fixed_cases() + gen_cases(args.count, args.seed)
    actuals = []
    for cb, guard, init_val in cases:
        machine.w32(DAT_SERVER_CB, init_val)
        state["events"].clear()
        state["exited"] = False
        machine.call(FUNC, cb, guard, limit=CALL_LIMIT)
        actuals.append((state["exited"], machine.r32(DAT_SERVER_CB), tuple(state["events"])))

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
