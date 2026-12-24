#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_004fbcd0: Store a per-column dword at [box + col*4 + 0x7c] for kind-4 textbox.

    cd tools/emu && .venv/bin/python textbox_set_column_value.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 004fbcd0
"""

import argparse
import hashlib
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x004FBCD0
STR_EMPTY = 0x006CC837
FN_ASSERT_FMT = 0x00408090
FN_ASSERT_LOG = 0x00408A60
FN_EXIT = 0x00681E09
CALL_LIMIT = 20000

CLAIMS = (
    "wrong_null_assert_line",
    "wrong_kind_assert_line",
    "wrong_col_assert_line",
    "wrong_box_kind",
    "wrong_base_offset",
    "wrong_col_stride",
)


class AssertAbort(Exception):
    pass


def s32(v):
    v &= 0xFFFFFFFF
    return v - 0x100000000 if (v & 0x80000000) else v


def fixed_cases():
    return [
        (False, 4, 0, 0x11111111),
        (True, 1, 0, 0x22222222),
        (True, 4, -1, 0x33333333),
        (True, 4, 0, 0x44444444),
        (True, 4, 1, 0x55555555),
        (True, 4, 4, 0x66666666),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    return [
        (
            rng.random() > 0.12,
            rng.choice((1, 2, 4, 4, 4, 5)),
            rng.choice((-2, -1, 0, 1, 2, 3, 4)),
            rng.getrandbits(32),
        )
        for _ in range(count)
    ]


def model(has_box, kind, col, val, defect=None):
    if not has_box:
        line = 0x2FB if defect == "wrong_null_assert_line" else 0x2FC
        return ("assert", line)
    want_kind = 1 if defect == "wrong_box_kind" else 4
    if kind != want_kind:
        line = 0x2FE if defect == "wrong_kind_assert_line" else 0x2FD
        return ("assert", line)
    if s32(col) < 0:
        line = 0x300 if defect == "wrong_col_assert_line" else 0x2FF
        return ("assert", line)
    slots = [0xAAAAAAAA] * 6
    if defect == "wrong_base_offset":
        return ("ok", tuple(slots))
    idx = (col * 2) if defect == "wrong_col_stride" else col
    if 0 <= idx < len(slots):
        slots[idx] = val & 0xFFFFFFFF
    return ("ok", tuple(slots))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x4FBCD0)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    box = machine.alloc(0x100)
    state = {"line": None}

    def on_assert_fmt(e):
        state["line"] = e.arg(0)
        return STR_EMPTY

    def on_assert_log(e):
        return 0

    def on_exit(e):
        raise AssertAbort()

    machine.hook(FN_ASSERT_FMT, on_assert_fmt, 0)
    machine.hook(FN_ASSERT_LOG, on_assert_log, 0)
    machine.hook(FN_EXIT, on_exit, 0)

    cases = fixed_cases() + gen_cases(args.count, args.seed)
    actuals = []
    for has_box, kind, col, val in cases:
        state["line"] = None
        machine.w32(box, kind)
        for i in range(6):
            machine.w32(box + 0x7C + i * 4, 0xAAAAAAAA)
        try:
            machine.call(
                FUNC,
                val & 0xFFFFFFFF,
                ecx=(box if has_box else 0),
                edx=(col & 0xFFFFFFFF),
                limit=CALL_LIMIT,
            )
            act = ("ok", tuple(machine.r32(box + 0x7C + i * 4) for i in range(6)))
        except AssertAbort:
            act = ("assert", state["line"])
        actuals.append(act)
        exp = model(has_box, kind, col, val)
        assert act == exp, f"mismatch {(has_box, kind, col, val)}: got {act}, exp {exp}"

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
