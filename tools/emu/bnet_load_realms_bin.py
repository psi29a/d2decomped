#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
r"""FUN_005182b0: Load Data\Global\Realms.bin into [obj+0x20] via FUN_0041b650.

    cd tools/emu && .venv/bin/python bnet_load_realms_bin.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 005182b0
"""

import argparse
import hashlib
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x005182B0
STR_REALMS = 0x006DECF0
STR_EMPTY = 0x006CC837
FN_LOAD_FILE = 0x0041B650
FN_ASSERT_FMT = 0x00408090
FN_ASSERT_LOG = 0x00408A60
FN_EXIT = 0x00681E09
CALL_LIMIT = 20000

CLAIMS = (
    "wrong_filename_ptr",
    "wrong_dst_offset",
    "nonzero_init_out_size",
    "wrong_trailing_flags",
    "invert_load_check",
    "wrong_assert_line",
)


class AssertAbort(Exception):
    pass


def fixed_cases():
    return [
        (0x10000000, 1),
        (0x10000000, 0),
        (0x20000040, 0x1234),
        (0x30000080, 0),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    return [
        (rng.getrandbits(32) & 0x7FFFFFF0, rng.choice((0, 1, 2, 0xFFFFFFFF)))
        for _ in range(count)
    ]


def model(obj, load_ret, defect=None):
    fn_ptr = (STR_REALMS + 4) if defect == "wrong_filename_ptr" else STR_REALMS
    dst = (obj + (0x24 if defect == "wrong_dst_offset" else 0x20)) & 0xFFFFFFFF
    init_sz = 1 if defect == "nonzero_init_out_size" else 0
    f3, f4 = (0, 1) if defect == "wrong_trailing_flags" else (0, 0)
    call_rec = (fn_ptr, dst, init_sz, f3, f4)
    failed = (load_ret != 0) if defect == "invert_load_check" else (load_ret == 0)
    if failed:
        line = 0x189 if defect == "wrong_assert_line" else 0x188
        return ("assert", line, call_rec)
    return ("ok", None, call_rec)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x5182B0)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    state = {"line": None, "call": None, "ret": 1}

    def on_load(e):
        p_sz = e.arg(2)
        state["call"] = (e.arg(0), e.arg(1), e.r32(p_sz), e.arg(3), e.arg(4))
        return state["ret"]

    def on_assert_fmt(e):
        state["line"] = e.arg(0)
        return STR_EMPTY

    def on_assert_log(e):
        return 0

    def on_exit(e):
        raise AssertAbort()

    machine.hook(FN_LOAD_FILE, on_load, 5)
    machine.hook(FN_ASSERT_FMT, on_assert_fmt, 0)
    machine.hook(FN_ASSERT_LOG, on_assert_log, 0)
    machine.hook(FN_EXIT, on_exit, 0)

    cases = fixed_cases() + gen_cases(args.count, args.seed)
    actuals = []
    for obj, load_ret in cases:
        state["line"] = None
        state["call"] = None
        state["ret"] = load_ret
        try:
            machine.call(FUNC, ecx=obj, limit=CALL_LIMIT)
            act = ("ok", None, state["call"])
        except AssertAbort:
            act = ("assert", state["line"], state["call"])
        actuals.append(act)
        exp = model(obj, load_ret)
        assert act == exp, f"mismatch {(obj, load_ret)}: got {act}, exp {exp}"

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
