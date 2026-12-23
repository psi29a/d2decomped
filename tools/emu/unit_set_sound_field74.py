#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_004cab00: Store a 32-bit dword at unit+0x74, asserting line 0xcb0 on null unit.

    cd tools/emu && .venv/bin/python unit_set_sound_field74.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 004cab00
"""

import argparse
import hashlib
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x004CAB00
ASSERT_CALLER = 0x00408090
ASSERT_LOG = 0x00408A60
EXIT_FN = 0x00681E09
ASSERT_STR = 0x006CC837
ASSERT_LINE = 0xCB0
CALL_LIMIT = 20000

CLAIMS = (
    "wrong_assert_line",
    "wrong_exit_code",
    "no_null_unit_assert",
    "wrong_field_offset",
    "truncate_low_byte",
    "store_zero_always",
)


def model(has_unit, init_70, init_74, arg_val, defect=None):
    if not has_unit:
        if defect == "no_null_unit_assert":
            return ("ret", init_70 & 0xFFFFFFFF, init_74 & 0xFFFFFFFF)
        line = ASSERT_LINE + 1 if defect == "wrong_assert_line" else ASSERT_LINE
        code = 0 if defect == "wrong_exit_code" else 0xFFFFFFFF
        return ("assert", ASSERT_STR, 0xCAFE0003, line, code)
    val = 0 if defect == "store_zero_always" else (arg_val & 0xFFFFFFFF)
    if defect == "truncate_low_byte":
        val = (init_74 & 0xFFFFFF00) | (val & 0xFF)
    if defect == "wrong_field_offset":
        return ("ret", val & 0xFFFFFFFF, init_74 & 0xFFFFFFFF)
    return ("ret", init_70 & 0xFFFFFFFF, val & 0xFFFFFFFF)


def fixed_cases():
    return [
        (False, 0x11111111, 0x22222222, 0x33333333),
        (True, 0xAAAAAAAA, 0xBBBBBBBB, 0x00000000),
        (True, 0xAAAAAAAA, 0xBBBBBBBB, 0x12345678),
        (True, 0x00000000, 0xFFFFFFFF, 0x80000001),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    for _ in range(count):
        cases.append((
            rng.choice((False, True, True, True)),
            rng.getrandbits(32),
            rng.getrandbits(32),
            rng.getrandbits(32),
        ))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x4CAB00)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    unit = machine.alloc(0x100)
    state = {"log": None, "exit": None}

    def h_caller(e):
        return 0xCAFE0003

    def h_log(e):
        state["log"] = (e.arg(0), e.arg(1), e.arg(2))
        return 0

    def h_exit(e):
        state["exit"] = e.arg(0)
        e.mu.emu_stop()
        return 0

    machine.hook(ASSERT_CALLER, h_caller, 0)
    machine.hook(ASSERT_LOG, h_log, 0)
    machine.hook(EXIT_FN, h_exit, 0)

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for has_unit, init_70, init_74, arg_val in cases:
        machine.w32(unit + 0x70, init_70)
        machine.w32(unit + 0x74, init_74)
        state["log"] = None
        state["exit"] = None
        machine.call(
            FUNC,
            arg_val,
            regs={"eax": unit if has_unit else 0},
            limit=CALL_LIMIT,
        )
        if state["exit"] is not None:
            actuals.append(("assert", *state["log"], state["exit"]))
        else:
            actuals.append(("ret", machine.r32(unit + 0x70), machine.r32(unit + 0x74)))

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
