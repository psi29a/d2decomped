#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_0041a880: Storm SFile async request-queue worker thread launcher.

    cd tools/emu && .venv/bin/python sfile_async_thread_start.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 0041a880
"""

import argparse
import hashlib
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x0041A880
IAT_CREATE_EVENT = 0x006CC228
IAT_CREATE_THREAD = 0x006CC250
IAT_SET_THREAD_PRIO = 0x006CC264
THREAD_HANDLE_ADDR = 0x00779034
THREAD_ID_ADDR = 0x00779040
EVENT_HANDLE_ADDR = 0x00779054
THREAD_PROC = 0x0041A550
CALL_LIMIT = 20000

CLAIMS = (
    "start_when_already_running",
    "wrong_event_args",
    "wrong_thread_proc",
    "wrong_tid_out_ptr",
    "skip_event_store",
    "wrong_thread_priority",
)


def model(init_thread, init_event, ev_ret, th_ret, defect=None):
    if init_thread != 0 and defect != "start_when_already_running":
        return ((), init_thread, init_event)
    ev_args = (1, 0, 0, 0) if defect == "wrong_event_args" else (0, 0, 0, 0)
    proc = 0x0041A554 if defect == "wrong_thread_proc" else THREAD_PROC
    tid_ptr = 0 if defect == "wrong_tid_out_ptr" else THREAD_ID_ADDR
    prio = 0 if defect == "wrong_thread_priority" else 1
    calls = (
        ("CreateEventA", ev_args),
        ("CreateThread", (0, 0, proc, 0, 0, tid_ptr)),
        ("SetThreadPriority", (th_ret, prio)),
    )
    out_event = init_event if defect == "skip_event_store" else ev_ret
    return (calls, th_ret, out_event)


def fixed_cases():
    return [
        (0, 0xAAAA, 0x1111, 0x2222),
        (0x9999, 0xBBBB, 0x3333, 0x4444),
        (0, 0, 0x12345678, 0x9ABCDEF0),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    for _ in range(count):
        init_th = 0 if rng.random() < 0.6 else rng.randint(1, 0xFFFFFFFF)
        cases.append((
            init_th,
            rng.getrandbits(32),
            rng.getrandbits(32),
            rng.getrandbits(32),
        ))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x41A880)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    state = {"ev_ret": 0, "th_ret": 0, "calls": []}

    def h_create_event(e):
        state["calls"].append(("CreateEventA", (e.arg(0), e.arg(1), e.arg(2), e.arg(3))))
        return state["ev_ret"], 4

    def h_create_thread(e):
        state["calls"].append((
            "CreateThread",
            (e.arg(0), e.arg(1), e.arg(2), e.arg(3), e.arg(4), e.arg(5)),
        ))
        return state["th_ret"], 6

    def h_set_prio(e):
        state["calls"].append(("SetThreadPriority", (e.arg(0), e.arg(1))))
        return 1, 2

    machine.slots[machine.r32(IAT_CREATE_EVENT)] = ("CreateEventA", h_create_event)
    machine.slots[machine.r32(IAT_CREATE_THREAD)] = ("CreateThread", h_create_thread)
    machine.slots[machine.r32(IAT_SET_THREAD_PRIO)] = ("SetThreadPriority", h_set_prio)

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for init_th, init_ev, ev_ret, th_ret in cases:
        state["ev_ret"] = ev_ret
        state["th_ret"] = th_ret
        state["calls"] = []
        machine.w32(THREAD_HANDLE_ADDR, init_th)
        machine.w32(EVENT_HANDLE_ADDR, init_ev)
        machine.call(FUNC, limit=CALL_LIMIT)
        actuals.append((
            tuple(state["calls"]),
            machine.r32(THREAD_HANDLE_ADDR),
            machine.r32(EVENT_HANDLE_ADDR),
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
