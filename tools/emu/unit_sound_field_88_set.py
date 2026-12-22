#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_004caca0: Unit sound field +0x88 setter with null-unit fatal assert (line 0xd08).

    cd tools/emu && .venv/bin/python unit_sound_field_88_set.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 004caca0
"""

import argparse
import hashlib
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x004CACA0
ASSERT_CALLER = 0x00408090
ASSERT_LOG = 0x00408A60
FATAL_EXIT = 0x00681E09
EMPTY_STR = 0x006CC837
LINE_NUM = 0x0D08
CALLER_TAG = 0x12345678
CALL_LIMIT = 20000

CLAIMS = (
    "skip_null_assert",
    "wrong_assert_line",
    "wrong_assert_str",
    "wrong_exit_code",
    "skip_store",
    "wrong_store_offset",
)


class _FatalExit(Exception):
    pass


def model(has_unit, val, defect=None):
    if not has_unit:
        if defect == "skip_null_assert":
            return (0, 0, ())
        line = (LINE_NUM + 1) if defect == "wrong_assert_line" else LINE_NUM
        sptr = (EMPTY_STR + 1) if defect == "wrong_assert_str" else EMPTY_STR
        code = 0 if defect == "wrong_exit_code" else 0xFFFFFFFF
        return (
            0,
            0,
            (
                ("caller", line),
                ("log", sptr, CALLER_TAG, line),
                ("exit", code),
            ),
        )
    if defect == "skip_store":
        return (0xCAFEBABE, 0x11111111, ())
    if defect == "wrong_store_offset":
        return (0xCAFEBABE, val & 0xFFFFFFFF, ())
    return (val & 0xFFFFFFFF, 0x11111111, ())


def fixed_cases():
    return [
        (False, 0x00000001),
        (True, 0x00000000),
        (True, 0xDEADBEEF),
        (True, 0xFFFFFFFF),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    for _ in range(count):
        cases.append((rng.choice((False, True, True)), rng.getrandbits(32)))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x4CACA0)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    unit = machine.alloc(0x100)
    state = {"events": []}

    def on_caller(e):
        state["events"].append(("caller", e.arg(0)))
        return CALLER_TAG

    def on_log(e):
        state["events"].append(("log", e.arg(0), e.arg(1), e.arg(2)))
        return 0

    def on_exit(e):
        state["events"].append(("exit", e.arg(0)))
        raise _FatalExit()

    machine.hook(ASSERT_CALLER, on_caller, 0)
    machine.hook(ASSERT_LOG, on_log, 0)
    machine.hook(FATAL_EXIT, on_exit, 0)

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for has_unit, val in cases:
        machine.w32(unit + 0x88, 0xCAFEBABE)
        machine.w32(unit + 0x84, 0x11111111)
        state["events"].clear()
        try:
            machine.call(FUNC, val & 0xFFFFFFFF, regs={"eax": unit if has_unit else 0}, limit=CALL_LIMIT)
            actuals.append((machine.r32(unit + 0x88), machine.r32(unit + 0x84), tuple(state["events"])))
        except _FatalExit:
            actuals.append((0, 0, tuple(state["events"])))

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
