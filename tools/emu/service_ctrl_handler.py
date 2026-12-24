#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_00406410: Win32 Service Control Handler.

    cd tools/emu && .venv/bin/python service_ctrl_handler.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 00406410
"""

import argparse
import hashlib
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x00406410
IAT_SET_SERVICE_STATUS = 0x006CC048
STUB_SET_SERVICE_STATUS = 0x00401000
DAT_STATUS_HANDLE = 0x0074C714
DAT_SERVICE_STATUS = 0x007065FC
DAT_CURRENT_STATE = 0x00706600
DAT_STOP_FLAG = 0x007065C0
CALL_LIMIT = 20000

CLAIMS = (
    "ignore_stop_1",
    "ignore_shutdown_5",
    "ignore_interrogate_4",
    "wrong_pending_state",
    "no_stop_flag",
    "interrogate_sets_stop_flag",
)


def model(ctrl, handle, init_state, init_stop, defect=None):
    st = init_state & 0xFFFFFFFF
    sf = init_stop & 0xFFFFFFFF
    events = []
    is_stop = (ctrl == 1 and defect != "ignore_stop_1") or (ctrl == 5 and defect != "ignore_shutdown_5")
    is_interrogate = ctrl == 4 and defect != "ignore_interrogate_4"
    if is_stop:
        st = 4 if defect == "wrong_pending_state" else 3
        events.append(("set_status", handle & 0xFFFFFFFF, DAT_SERVICE_STATUS, st))
        if defect != "no_stop_flag":
            sf = 1
    elif is_interrogate:
        events.append(("set_status", handle & 0xFFFFFFFF, DAT_SERVICE_STATUS, st))
        if defect == "interrogate_sets_stop_flag":
            sf = 1
    return (st, sf, tuple(events))


def fixed_cases():
    return [
        (1, 0x1111, 4, 0),
        (4, 0x2222, 4, 0),
        (5, 0x3333, 4, 0),
        (0, 0x4444, 4, 0),
        (2, 0x5555, 4, 0),
        (3, 0x6666, 4, 0),
        (6, 0x7777, 4, 0),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    for _ in range(count):
        cases.append((
            rng.choice([0, 1, 2, 3, 4, 5, 6, 128]),
            rng.getrandbits(32),
            rng.choice([1, 2, 4]),
            rng.choice([0, 2]),
        ))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x406410)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    machine.w32(IAT_SET_SERVICE_STATUS, STUB_SET_SERVICE_STATUS)
    state = {"events": []}

    def on_set_status(e):
        state["events"].append((
            "set_status",
            e.arg(0),
            e.arg(1),
            e.r32(DAT_CURRENT_STATE),
        ))
        return 1

    machine.hook(STUB_SET_SERVICE_STATUS, on_set_status, 2)

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for ctrl, handle, init_state, init_stop in cases:
        state["events"].clear()
        machine.w32(DAT_STATUS_HANDLE, handle)
        machine.w32(DAT_CURRENT_STATE, init_state)
        machine.w32(DAT_STOP_FLAG, init_stop)
        machine.call(FUNC, ctrl & 0xFFFFFFFF, limit=CALL_LIMIT)
        actuals.append((
            machine.r32(DAT_CURRENT_STATE),
            machine.r32(DAT_STOP_FLAG),
            tuple(state["events"]),
        ))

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
