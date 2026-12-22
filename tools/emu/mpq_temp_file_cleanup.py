#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_00506990: Validate context tag 9, release handle at +0x140, and optionally DeleteFileA(+0x40).

    cd tools/emu && .venv/bin/python mpq_temp_file_cleanup.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 00506990
"""

import argparse
import hashlib
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x00506990
G_KEEP_FILE = 0x0087E968
FN_ERR_STR = 0x00408090
FN_LOG_ERR = 0x00408A60
FN_EXIT = 0x00681E09
FN_CLOSE_SUB = 0x004F5E80
IAT_DELETE_FILE = 0x006CC1A0
CALL_LIMIT = 20000

CLAIMS = (
    "wrong_type_check_value",
    "skip_fatal_on_bad_type",
    "wrong_4f5e80_offset",
    "invert_delete_guard",
    "wrong_delete_path_offset",
    "return_zero",
)


def fixed_cases():
    return [
        (9, 0),
        (9, 1),
        (8, 0),
        (0, 1),
        (10, 0),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    return [(rng.choice((0, 8, 9, 9, 9, 10)), rng.choice((0, 1, 2))) for _ in range(count)]


def model(tag, keep_flag, ctx_addr, defect=None):
    expected_tag = 8 if defect == "wrong_type_check_value" else 9
    if tag != expected_tag:
        if defect == "skip_fatal_on_bad_type":
            return (False, 1, ())
        return (True, 0, ())
    sub_off = 0x100 if defect == "wrong_4f5e80_offset" else 0x140
    events = [("sub", ctx_addr + sub_off)]
    do_del = (keep_flag != 0) if defect == "invert_delete_guard" else (keep_flag == 0)
    if do_del:
        del_off = 0x80 if defect == "wrong_delete_path_offset" else 0x40
        events.append(("del", ctx_addr + del_off))
    ret = 0 if defect == "return_zero" else 1
    return (False, ret, tuple(events))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x506990)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    ctx = machine.alloc(0x200)
    events = []
    st = {"fatal": False}

    def h_err_str(e):
        assert e.arg(0) == 0x66
        return 0xBEEF

    def h_log_err(e):
        assert e.arg(0) == 0x006CC837
        assert e.arg(1) == 0xBEEF
        return 0

    def h_exit(e):
        assert e.arg(0) == 0xFFFFFFFF
        st["fatal"] = True
        e.mu.emu_stop()
        return 0

    def h_sub(e):
        events.append(("sub", e.arg(0)))
        return 0

    def h_del(e):
        events.append(("del", e.arg(0)))
        return 1, 1

    machine.hook(FN_ERR_STR, h_err_str, 0)
    machine.hook(FN_LOG_ERR, h_log_err, 0)
    machine.hook(FN_EXIT, h_exit, 0)
    machine.hook(FN_CLOSE_SUB, h_sub, 1)
    machine.slots[machine.r32(IAT_DELETE_FILE)] = ("DeleteFileA", h_del)

    cases = fixed_cases() + gen_cases(args.count, args.seed)
    actuals = []
    for tag, keep_flag in cases:
        events.clear()
        st["fatal"] = False
        machine.w32(ctx, tag)
        machine.w32(G_KEEP_FILE, keep_flag)
        eax = machine.call(FUNC, ctx, limit=CALL_LIMIT)
        actuals.append((st["fatal"], 0 if st["fatal"] else (eax & 0xFFFFFFFF), tuple(events)))

    for idx, (c, act) in enumerate(zip(cases, actuals, strict=True)):
        exp = model(*c, ctx)
        assert act == exp, f"case {idx} mismatch: actual={act} expected={exp}"

    print(f"OK: {len(cases)} cases")
    if args.mutation_check:
        for defect in CLAIMS:
            caught = any(
                act != model(*c, ctx, defect=defect)
                for c, act in zip(cases, actuals, strict=True)
            )
            assert caught, f"mutation not caught: {defect}"
        print(f"MUTATION-CHECK OK: {len(CLAIMS)}/{len(CLAIMS)} caught")


if __name__ == "__main__":
    main()
