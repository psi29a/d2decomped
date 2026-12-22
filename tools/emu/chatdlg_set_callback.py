#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_0043f930: Close all chat dialog boxes and install the chat callback (DAT_0077bda4).

    cd tools/emu && .venv/bin/python chatdlg_set_callback.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 0043f930
"""

import argparse
import hashlib
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x0043F930
ASSERT_CALLER = 0x00408090
ASSERT_LOG = 0x00408A60
EXIT_FN = 0x00681E09
CHATDLG_CLOSE_ALL = 0x0043F8C0
DAT_CALLBACK = 0x0077BDA4
STR_ASSERT_TAG = 0x006CC837
LINE_NO = 0x559
CALL_LIMIT = 20000

CLAIMS = (
    "no_null_assert",
    "wrong_assert_line",
    "skip_close_all",
    "skip_store_callback",
    "use_first_arg_as_callback",
    "wrong_return_val",
)


def fixed_cases():
    return [
        (0x1111, 0, 0xAAAA),
        (0x1111, 0x2222, 0xAAAA),
        (0, 0x5555, 0xBBBB),
        (0x9999, 0x8888, 0),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    out = []
    for _ in range(count):
        a0 = rng.getrandbits(32)
        cb = 0 if rng.random() < 0.25 else (rng.getrandbits(32) | 1)
        init_cb = rng.getrandbits(32)
        out.append((a0, cb, init_cb))
    return out


def model(a0, cb, init_cb, defect=None):
    chosen = a0 if defect == "use_first_arg_as_callback" else cb
    if chosen == 0 and defect != "no_null_assert":
        line = (LINE_NO + 1) if defect == "wrong_assert_line" else LINE_NO
        return (
            None,
            init_cb & 0xFFFFFFFF,
            (("assert_log", STR_ASSERT_TAG, 0xCAFEBABE, line), ("exit", 0xFFFFFFFF)),
        )
    events = () if defect == "skip_close_all" else (("close_all",),)
    stored = (init_cb & 0xFFFFFFFF) if defect == "skip_store_callback" else (chosen & 0xFFFFFFFF)
    ret = 0 if defect == "wrong_return_val" else 1
    return (ret, stored, events)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x43F930)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    state = {"events": [], "exited": False}

    def on_caller(e):
        return 0xCAFEBABE

    def on_log(e):
        state["events"].append(("assert_log", e.arg(0), e.arg(1), e.arg(2)))
        return 0

    def on_exit(e):
        state["events"].append(("exit", e.arg(0)))
        state["exited"] = True
        e.mu.emu_stop()
        return 0

    def on_close(e):
        state["events"].append(("close_all",))
        return 0

    machine.hook(ASSERT_CALLER, on_caller, 0)
    machine.hook(ASSERT_LOG, on_log, 0)
    machine.hook(EXIT_FN, on_exit, 0)
    machine.hook(CHATDLG_CLOSE_ALL, on_close, 0)

    cases = fixed_cases() + gen_cases(args.count, args.seed)
    actuals = []
    for a0, cb, init_cb in cases:
        machine.w32(DAT_CALLBACK, init_cb)
        state["events"].clear()
        state["exited"] = False
        ret = machine.call(FUNC, a0, cb, limit=CALL_LIMIT)
        actuals.append((None if state["exited"] else ret, machine.r32(DAT_CALLBACK), tuple(state["events"])))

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
