#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_00474390: Store three overlay bytes at +0x25..+0x27 with null-pointer assert.

    cd tools/emu && .venv/bin/python unit_overlay_bytes_set.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 00474390
"""

import argparse
import hashlib
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x00474390
ASSERT_CALLER = 0x00408090
ASSERT_REPORT = 0x00408A60
FATAL_EXIT = 0x00681E09
ASSERT_STR = 0x006CC837
ASSERT_LINE = 0x167
CALL_LIMIT = 20000

CLAIMS = (
    "wrong_assert_line",
    "wrong_exit_code",
    "wrong_offset_25",
    "swap_b1_b2",
    "zero_b0",
    "skip_null_assert",
)


def model(is_null, b0, b1, b2, caller_ret, defect=None):
    if is_null and defect != "skip_null_assert":
        line = ASSERT_LINE + 1 if defect == "wrong_assert_line" else ASSERT_LINE
        code = 0 if defect == "wrong_exit_code" else 0xFFFFFFFF
        return (True, (ASSERT_STR, caller_ret, line), code, (0, 0, 0, 0))
    v0 = 0 if defect == "zero_b0" else (b0 & 0xFF)
    v1, v2 = ((b2 & 0xFF, b1 & 0xFF) if defect == "swap_b1_b2" else (b1 & 0xFF, b2 & 0xFF))
    if defect == "wrong_offset_25":
        mem = (v0, 0, v1, v2)
    else:
        mem = (0, v0, v1, v2)
    return (False, None, None, mem)


def fixed_cases():
    return [
        (True, 0x11, 0x22, 0x33, 0x004743A1),
        (False, 0x11, 0x22, 0x33, 0x004743A1),
        (False, 0xFF, 0x00, 0xAB, 0x004743A1),
        (False, 0x01, 0x02, 0x03, 0x004743A1),
        (False, 0x80, 0x7F, 0x55, 0x004743A1),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    for _ in range(count):
        cases.append((
            rng.choice((False, False, False, True)),
            rng.getrandbits(32),
            rng.getrandbits(32),
            rng.getrandbits(32),
            0x004743A1,
        ))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x474390)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    obj = machine.alloc(0x40)
    state = {"fatal": None, "exited": False, "exit_code": None, "caller_ret": 0}

    def on_caller(e):
        return state["caller_ret"]

    def on_report(e):
        state["fatal"] = (e.arg(0), e.arg(1), e.arg(2))
        return 0

    def on_exit(e):
        state["exited"] = True
        state["exit_code"] = e.arg(0)
        e.mu.emu_stop()
        return 0

    machine.hook(ASSERT_CALLER, on_caller, 0)
    machine.hook(ASSERT_REPORT, on_report, 0)
    machine.hook(FATAL_EXIT, on_exit, 0)

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for is_null, b0, b1, b2, caller_ret in cases:
        machine.mu.mem_write(obj + 0x24, b"\x00\x00\x00\x00")
        state["fatal"] = None
        state["exited"] = False
        state["exit_code"] = None
        state["caller_ret"] = caller_ret
        machine.call(
            FUNC,
            b1,
            b2,
            ecx=(0 if is_null else obj),
            edx=b0,
            limit=CALL_LIMIT,
        )
        mem = tuple(machine.mu.mem_read(obj + 0x24, 4))
        actuals.append((state["exited"], state["fatal"], state["exit_code"], mem))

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
