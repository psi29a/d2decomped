#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_0043a950: Copy realm string, persist Preferred Realm to registry, reset UI state.

    cd tools/emu && .venv/bin/python char_select_preferred_realm_save.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 0043a950
"""

import argparse
import hashlib
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x0043A950
STR_COPY = 0x004135D0
REG_SET_STRING = 0x00415070
POST_STEP = 0x0042F3F0
FLAGS_RESET = 0x0043A730
BUF_DST = 0x00779A40
BUF_SRC = 0x00779C88
KEY_NAME = 0x006CC8B8
VAL_NAME = 0x006D4C5C
G_MODE_FLAG = 0x007795EC
G_CLEAR_FLAG = 0x00779C6C
CALL_LIMIT = 20000

CLAIMS = (
    "wrong_copy_limit",
    "wrong_reg_flags",
    "check_nonzero_instead_of_1",
    "skip_flags_reset",
    "skip_clear_779c6c",
    "return_zero",
)


def model(mode_flag, init_clear, defect=None):
    copy_lim = 0x7FFFFFFE if defect == "wrong_copy_limit" else 0x7FFFFFFF
    reg_flags = 1 if defect == "wrong_reg_flags" else 0
    events = [
        ("copy", BUF_DST, BUF_SRC, copy_lim),
        ("reg", KEY_NAME, VAL_NAME, reg_flags, BUF_DST),
    ]
    do_extra = (mode_flag != 0) if defect == "check_nonzero_instead_of_1" else (mode_flag == 1)
    if do_extra:
        events.append(("post",))
        if defect != "skip_flags_reset":
            events.append(("flags_reset",))
    out_clear = init_clear if defect == "skip_clear_779c6c" else 0
    ret = 0 if defect == "return_zero" else 1
    return ret, out_clear, tuple(events)


def fixed_cases():
    return [
        (0, 1),
        (1, 0x55),
        (2, 0xAA),
        (0xFFFFFFFF, 0x1234),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    for _ in range(count):
        mode_flag = rng.choice((0, 1, 1, 2, 3))
        init_clear = rng.randint(1, 0xFFFFFFFF)
        cases.append((mode_flag, init_clear))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x43A950)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    events = []

    def hook_copy(e):
        events.append(("copy", e.arg(0), e.arg(1), e.arg(2)))
        return 0

    def hook_reg(e):
        events.append(("reg", e.arg(0), e.arg(1), e.arg(2), e.arg(3)))
        return 1

    def hook_post(_e):
        events.append(("post",))
        return 0

    def hook_reset(_e):
        events.append(("flags_reset",))
        return 0

    machine.hook(STR_COPY, hook_copy, 3)
    machine.hook(REG_SET_STRING, hook_reg, 4)
    machine.hook(POST_STEP, hook_post, 0)
    machine.hook(FLAGS_RESET, hook_reset, 0)

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for mode_flag, init_clear in cases:
        events.clear()
        machine.w32(G_MODE_FLAG, mode_flag)
        machine.w32(G_CLEAR_FLAG, init_clear)
        ret = machine.call(FUNC, 0, limit=CALL_LIMIT)
        actuals.append((ret, machine.r32(G_CLEAR_FLAG), tuple(events)))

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
