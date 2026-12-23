#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_004fbc80: Set column value on type-4 textbox control with fatal bounds checks.

    cd tools/emu && .venv/bin/python textbox_column_value_set.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 004fbc80
"""

import argparse
import hashlib
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x004FBC80
ASSERT_CALLER = 0x00408090
ASSERT_REPORT = 0x00408A60
EXIT_FN = 0x00681E09
EMPTY_STR = 0x006CC837
CALL_LIMIT = 20000
COLUMN_FIELDS = ("column_0", "column_1", "column_2", "column_3", "column_4")

CLAIMS = (
    "wrong_null_line",
    "wrong_type_const",
    "wrong_type_line",
    "allow_negative_col",
    "allow_eq_max_col",
    "wrong_offset",
)


def s32(v):
    v &= 0xFFFFFFFF
    return v - 0x100000000 if v >= 0x80000000 else v


def model(has_box, box_type, max_cols, col, val, init_cols, defect=None):
    cols = list(init_cols)
    if not has_box:
        line = 0x2EE if defect == "wrong_null_line" else 0x2EF
        return tuple(cols), ("fatal", line)
    want_type = 3 if defect == "wrong_type_const" else 4
    if box_type != want_type:
        line = 0x2F1 if defect == "wrong_type_line" else 0x2F0
        return tuple(cols), ("fatal", line)
    scol = s32(col)
    smax = s32(max_cols)
    neg_fail = False if defect == "allow_negative_col" else (scol < 0)
    hi_fail = (scol > smax) if defect == "allow_eq_max_col" else (scol >= smax)
    if neg_fail or hi_fail:
        return tuple(cols), ("fatal", 0x2F2)
    idx = (scol - 1) if defect == "wrong_offset" else scol
    if 0 <= idx < len(cols):
        cols[idx] = val & 0xFFFFFFFF
    return tuple(cols), ("ok",)


def fixed_cases():
    z = (0xA0, 0xA1, 0xA2, 0xA3, 0xA4)
    return [
        (False, 4, 5, 0, 0x1234, z),
        (True, 3, 5, 0, 0x1234, z),
        (True, 4, 5, -1, 0x1234, z),
        (True, 4, 5, 5, 0x1234, z),
        (True, 4, 5, 0, 0x1111, z),
        (True, 4, 5, 2, 0x2222, z),
        (True, 4, 5, 4, 0x4444, z),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    for _ in range(count):
        has_box = rng.choice((True, True, True, False))
        box_type = rng.choice((4, 4, 4, 3, 5))
        max_cols = rng.randint(1, 5)
        col = rng.choice((-2, -1, 0, 1, 2, 3, 4, 5, max_cols))
        val = rng.randint(0, 0xFFFFFFFF)
        init_cols = tuple(rng.randint(0, 0xFFFF) for _ in range(5))
        cases.append((has_box, box_type, max_cols, col, val, init_cols))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x4FBC80)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    box = machine.alloc(0xA0)
    box_view = machine.view("textbox", box)
    state = {"fatal": None, "exited": False}

    def hook_caller(_e):
        return 0xCAFEBABE

    def hook_report(e):
        assert e.arg(0) == EMPTY_STR
        assert e.arg(1) == 0xCAFEBABE
        state["fatal"] = e.arg(2)
        return 0

    def hook_exit(e):
        assert e.arg(0) == 0xFFFFFFFF
        state["exited"] = True
        e.mu.emu_stop()
        return 0

    machine.hook(ASSERT_CALLER, hook_caller, 0)
    machine.hook(ASSERT_REPORT, hook_report, 0)
    machine.hook(EXIT_FN, hook_exit, 0)

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for has_box, box_type, max_cols, col, val, init_cols in cases:
        state["fatal"] = None
        state["exited"] = False
        box_view.type = box_type
        box_view.max_cols = max_cols
        for field, iv in zip(COLUMN_FIELDS, init_cols, strict=True):
            setattr(box_view, field, iv)
        machine.call(
            FUNC,
            val & 0xFFFFFFFF,
            ecx=box if has_box else 0,
            edx=col & 0xFFFFFFFF,
            limit=CALL_LIMIT,
        )
        out_cols = tuple(getattr(box_view, field) for field in COLUMN_FIELDS)
        if state["fatal"] is not None:
            assert state["exited"], "fatal report without exit hook"
        status = ("fatal", state["fatal"]) if state["fatal"] is not None else ("ok",)
        actuals.append((out_cols, status))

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
