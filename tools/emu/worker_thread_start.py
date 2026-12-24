#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_006bc620: Create unnamed event (+0x114) and start worker thread 0x6bc560 (+0).

    cd tools/emu && .venv/bin/python worker_thread_start.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 006bc620
"""

import argparse
import hashlib
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x006BC620
THREAD_PROC = 0x006BC560
IAT_CREATE_EVENT = 0x006CC228
IAT_CREATE_THREAD = 0x006CC250
STUB_EVENT = 0x00401000
STUB_THREAD = 0x00401010
CALL_LIMIT = 20000

CLAIMS = (
    "skip_null_guard",
    "skip_already_started_guard",
    "skip_zero_124",
    "skip_store_event",
    "wrong_thread_proc",
    "wrong_return_val",
)


def model(is_null, init_h, init_124, ev_h, th_h, defect=None):
    if is_null and defect != "skip_null_guard":
        return ((), 0, init_h, init_124, 0)
    if (not is_null) and init_h != 0 and defect != "skip_already_started_guard":
        return ((), 0, init_h, init_124, 0)
    f124 = init_124 if defect == "skip_zero_124" else 0
    proc = 0 if defect == "wrong_thread_proc" else THREAD_PROC
    events = (
        ("event", 0, 0, 0, 0),
        ("thread", 0, 0, proc, True, 0, True),
    )
    stored_ev = 0 if defect == "skip_store_event" else (ev_h & 0xFFFFFFFF)
    stored_th = th_h & 0xFFFFFFFF
    ret = 0 if defect == "wrong_return_val" else stored_th
    return (events, ret, stored_th, f124, stored_ev)


def fixed_cases():
    return [
        (True, 0, 99, 0x101, 0x202),
        (False, 0x555, 99, 0x101, 0x202),
        (False, 0, 77, 0x303, 0x404),
        (False, 0, 0, 0x505, 0x606),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    for _ in range(count):
        is_null = rng.randrange(5) == 0
        init_h = 0 if rng.randrange(3) != 0 else rng.randint(1, 0xFFFF)
        cases.append((
            is_null,
            init_h,
            rng.randint(1, 0xFFFF),
            rng.randint(1, 0xFFFF),
            rng.randint(1, 0xFFFF),
        ))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x6BC620)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    obj = machine.alloc(0x140)
    machine.w32(IAT_CREATE_EVENT, STUB_EVENT)
    machine.w32(IAT_CREATE_THREAD, STUB_THREAD)
    state = {"events": [], "ev_h": 0, "th_h": 0}

    def on_event(e):
        state["events"].append(("event", e.arg(0), e.arg(1), e.arg(2), e.arg(3)))
        return state["ev_h"]

    def on_thread(e):
        state["events"].append((
            "thread",
            e.arg(0),
            e.arg(1),
            e.arg(2),
            e.arg(3) == obj,
            e.arg(4),
            e.arg(5) == obj + 4,
        ))
        return state["th_h"]

    machine.hook(STUB_EVENT, on_event, 4)
    machine.hook(STUB_THREAD, on_thread, 6)

    cases = gen_cases(args.count, args.seed)
    observed = []
    for is_null, init_h, init_124, ev_h, th_h in cases:
        state["events"].clear()
        state["ev_h"] = ev_h
        state["th_h"] = th_h
        machine.w32(obj + 0x00, init_h)
        machine.w32(obj + 0x114, 0)
        machine.w32(obj + 0x124, init_124)

        ret = machine.call(FUNC, 0 if is_null else obj, limit=CALL_LIMIT)
        got = (
            tuple(state["events"]),
            ret,
            machine.r32(obj + 0x00),
            machine.r32(obj + 0x124),
            machine.r32(obj + 0x114),
        )
        want = model(is_null, init_h, init_124, ev_h, th_h)
        assert got == want, f"mismatch: {got} != {want}"
        observed.append(got)

    print(f"OK: {len(cases)} cases matched FUN_{FUNC:08x}")
    if args.mutation_check:
        for claim in CLAIMS:
            caught = any(
                model(*case, defect=claim) != obs
                for case, obs in zip(cases, observed)
            )
            assert caught, f"mutation {claim} was not caught"
        print(f"MUTATION-CHECK OK: {len(CLAIMS)}/{len(CLAIMS)} caught")


if __name__ == "__main__":
    main()
