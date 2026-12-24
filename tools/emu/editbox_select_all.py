#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_004fdd00: Select all text in a D2Win editbox (kind == 1).

    cd tools/emu && .venv/bin/python editbox_select_all.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 004fdd00
"""

import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x004FDD00
FN_ASSERT_FMT = 0x00408090
FN_ASSERT_LOG = 0x00408A60
FN_EXIT = 0x00681E09
FN_WSTRLEN = 0x00526800
CALL_LIMIT = 20000

CLAIMS = (
    "wrong_null_assert_line",
    "wrong_kind_assert_line",
    "wrong_box_kind",
    "nonzero_sel_start",
    "wrong_text_offset",
    "skip_store_sel_end",
)


class AssertAbort(Exception):
    pass


def fixed_cases():
    return [
        (False, 1, 0),
        (True, 0, 5),
        (True, 2, 5),
        (True, 1, 0),
        (True, 1, 12),
        (True, 1, 255),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    return [
        (
            rng.random() > 0.15,
            rng.choice((0, 1, 1, 1, 2, 4)),
            rng.randint(0, 512),
        )
        for _ in range(count)
    ]


def model(has_box, kind, text_len, defect=None):
    if not has_box:
        line = 0x1B4 if defect == "wrong_null_assert_line" else 0x1B3
        return ("assert", line)
    want_kind = 2 if defect == "wrong_box_kind" else 1
    if kind != want_kind:
        line = 0x1B6 if defect == "wrong_kind_assert_line" else 0x1B5
        return ("assert", line)
    sel_start = 1 if defect == "nonzero_sel_start" else 0
    txt_off = 0x58 if defect == "wrong_text_offset" else 0x5C
    sel_end = 0xDEAD if defect == "skip_store_sel_end" else text_len
    return ("ok", sel_start, sel_end, txt_off)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x4FDD00)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    box = machine.alloc(0x100)
    state = {"line": None, "text_len": 0, "txt_off": None}

    def on_assert_fmt(e):
        state["line"] = e.arg(0)
        return 0x6CC837

    def on_assert_log(e):
        return 0

    def on_exit(e):
        raise AssertAbort()

    def on_wstrlen(e):
        state["txt_off"] = e.mu.reg_read(UC_X86_REG_ECX) - box
        return state["text_len"]

    machine.hook(FN_ASSERT_FMT, on_assert_fmt, 0)
    machine.hook(FN_ASSERT_LOG, on_assert_log, 0)
    machine.hook(FN_EXIT, on_exit, 0)
    machine.hook(FN_WSTRLEN, on_wstrlen, 0)

    cases = fixed_cases() + gen_cases(args.count, args.seed)
    actuals = []
    for has_box, kind, text_len in cases:
        state["line"] = None
        state["text_len"] = text_len
        state["txt_off"] = None
        machine.w32(box, kind)
        machine.w32(box + 0x54, 0xBEEF)
        machine.w32(box + 0x58, 0xDEAD)
        try:
            machine.call(FUNC, ecx=(box if has_box else 0), limit=CALL_LIMIT)
            act = ("ok", machine.r32(box + 0x54), machine.r32(box + 0x58), state["txt_off"])
        except AssertAbort:
            act = ("assert", state["line"])
        actuals.append(act)
        exp = model(has_box, kind, text_len)
        assert act == exp, f"mismatch {(has_box, kind, text_len)}: got {act}, exp {exp}"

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
