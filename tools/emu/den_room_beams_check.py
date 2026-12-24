#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_0046be60: Den of Evil room beam trigger on room activation.

    cd tools/emu && .venv/bin/python den_room_beams_check.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 0046be60
"""

import argparse
import hashlib
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x0046BE60
GET_FILE = 0x00408090
ASSERT_LOG = 0x00408A60
EXIT_FN = 0x00681E09
ROOM_LEVEL_ID = 0x0061A1B0
SPAWN_BEAMS = 0x0046AF70
BEAMS_FLAG_ADDR = 0x007A745C
ASSERT_FMT = 0x006CC837
ASSERT_LINE = 0x344
DEN_LEVEL = 8
FILE_STR_PTR = 0x12345678
CALL_LIMIT = 20000

CLAIMS = (
    "skip_null_assert",
    "wrong_assert_line",
    "wrong_level_id",
    "ignore_global_flag",
    "invert_global_flag",
    "skip_beams_call",
)


def model(room_ptr, level_id, beams_flag, defect=None):
    if room_ptr == 0 and defect != "skip_null_assert":
        line = 0x345 if defect == "wrong_assert_line" else ASSERT_LINE
        return ("assert", (ASSERT_FMT, FILE_STR_PTR, line), 0xFFFFFFFF, None)
    lvl_target = 7 if defect == "wrong_level_id" else DEN_LEVEL
    if defect == "ignore_global_flag":
        flag_ok = True
    elif defect == "invert_global_flag":
        flag_ok = beams_flag == 0
    else:
        flag_ok = beams_flag != 0
    beams_arg = None
    if level_id == lvl_target and flag_ok and defect != "skip_beams_call":
        beams_arg = room_ptr
    return ("ok", None, None, beams_arg)


def fixed_cases():
    return [
        (0, 8, 1),
        (0x1000, 8, 1),
        (0x1000, 8, 0),
        (0x1000, 7, 1),
        (0x2000, 8, 0x1234),
        (0x3000, 0, 1),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    for _ in range(count):
        room = 0 if rng.random() < 0.1 else rng.randint(1, 0x7FFFFFFF)
        lvl = rng.choice([0, 1, 7, 8, 9, rng.randint(0, 136)])
        flag = rng.choice([0, 1, rng.getrandbits(32)])
        cases.append((room, lvl, flag))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x46BE60)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    state = {"room": 0, "level": 0, "assert_args": None, "exit_code": None, "beams_arg": None}

    def h_get_file(e):
        return FILE_STR_PTR

    def h_assert_log(e):
        state["assert_args"] = (e.arg(0), e.arg(1), e.arg(2))
        return 0

    def h_exit(e):
        state["exit_code"] = e.arg(0)
        e.mu.emu_stop()
        return 0

    def h_room_level(e):
        assert e.arg(0) == state["room"]
        return state["level"]

    def h_spawn_beams(e):
        state["beams_arg"] = e.arg(0)
        return 0

    machine.hook(GET_FILE, h_get_file, 0)
    machine.hook(ASSERT_LOG, h_assert_log, 0)
    machine.hook(EXIT_FN, h_exit, 0)
    machine.hook(ROOM_LEVEL_ID, h_room_level, 1)
    machine.hook(SPAWN_BEAMS, h_spawn_beams, 1)

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for room_ptr, level_id, beams_flag in cases:
        state["room"] = room_ptr
        state["level"] = level_id
        state["assert_args"] = None
        state["exit_code"] = None
        state["beams_arg"] = None
        machine.w32(BEAMS_FLAG_ADDR, beams_flag)
        machine.call(FUNC, ecx=room_ptr, limit=CALL_LIMIT)
        kind = "assert" if state["exit_code"] is not None else "ok"
        actuals.append((kind, state["assert_args"], state["exit_code"], state["beams_arg"]))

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
