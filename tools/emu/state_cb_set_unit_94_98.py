#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_004d8960: State set-callback (table index 4) applying stats 0x161 and 0x162 via unit_set_94_98_wrapper.

    cd tools/emu && .venv/bin/python state_cb_set_unit_94_98.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 004d8960
"""

import argparse
import hashlib
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x004D8960
GET_LIST = 0x006256B0
GET_STAT = 0x00625D00
SET_94_98 = 0x00621CC0
CALL_LIMIT = 20000

CLAIMS = (
    "wrong_bound_le6",
    "signed_bound",
    "wrong_stat1",
    "wrong_stat2",
    "swap_stat_args",
    "skip_set",
)


def s32(v):
    v &= 0xFFFFFFFF
    return v - 0x100000000 if v >= 0x80000000 else v


def model(unit, state_id, list_ptr, v161, v162, defect=None):
    events = [("list", unit, state_id)]
    if list_ptr != 0:
        st1 = 0x160 if defect == "wrong_stat1" else 0x161
        events.append(("stat", list_ptr, st1, 0))
        u1 = v161 & 0xFFFFFFFF
        if defect == "wrong_bound_le6":
            ok = u1 <= 6
        elif defect == "signed_bound":
            ok = s32(u1) < 6
        else:
            ok = u1 < 6
        if ok:
            st2 = 0x163 if defect == "wrong_stat2" else 0x162
            events.append(("stat", list_ptr, st2, 0))
            if defect != "skip_set":
                if defect == "swap_stat_args":
                    events.append(("set", unit, v162 & 0xFFFFFFFF, u1))
                else:
                    events.append(("set", unit, u1, v162 & 0xFFFFFFFF))
    return tuple(events)


def fixed_cases():
    return [
        (0x1000, 4, 0, 0, 0),
        (0x1000, 4, 0x2000, 0, 0x11),
        (0x1000, 4, 0x2000, 5, 0x22),
        (0x1000, 4, 0x2000, 6, 0x33),
        (0x1000, 4, 0x2000, 0xFFFFFFFF, 0x44),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    for _ in range(count):
        lp = 0 if rng.random() < 0.2 else rng.randint(1, 0x7FFFFFFF)
        v1 = rng.choice((0, 1, 5, 6, 7, 0xFFFFFFFF, rng.getrandbits(32)))
        cases.append((rng.getrandbits(32), rng.getrandbits(32), lp, v1, rng.getrandbits(32)))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x4D8960)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    state = {"events": [], "list_ptr": 0, "v161": 0, "v162": 0}

    def on_list(e):
        state["events"].append(("list", e.arg(0), e.arg(1)))
        return state["list_ptr"]

    def on_stat(e):
        st = e.arg(1)
        state["events"].append(("stat", e.arg(0), st, e.arg(2)))
        return state["v161"] if st == 0x161 else state["v162"]

    def on_set(e):
        state["events"].append(("set", e.arg(0), e.arg(1), e.arg(2)))
        return 0

    machine.hook(GET_LIST, on_list, 2)
    machine.hook(GET_STAT, on_stat, 3)
    machine.hook(SET_94_98, on_set, 3)

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for unit, sid, lp, v1, v2 in cases:
        state["events"].clear()
        state["list_ptr"] = lp
        state["v161"] = v1
        state["v162"] = v2
        machine.call(FUNC, ecx=unit, edx=sid, limit=CALL_LIMIT)
        actuals.append(tuple(state["events"]))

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
