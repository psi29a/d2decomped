#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_004ad890: Monster unique callback applying arithmetic half of stat 0xc via FUN_004ad6e0(..., 0xc3).

    cd tools/emu && .venv/bin/python mon_unique_apply_c3.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 004ad890
"""

import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EAX

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x004AD890
FN_QUERY = 0x00621810
STAT_VAL = 0x00625480
FN_APPLY = 0x004AD6E0
CALL_LIMIT = 20000

CLAIMS = (
    "ignore_flag_zero",
    "logical_shift",
    "no_shift",
    "wrong_mode_check",
    "wrong_out_check",
    "wrong_apply_id",
)


def s32(v):
    v &= 0xFFFFFFFF
    return v - 0x100000000 if v >= 0x80000000 else v


def model(unit_ptr, mode, flag, query_out, stat_val, defect=None):
    events = []
    if flag == 0 and defect != "ignore_flag_zero":
        return tuple(events)
    events.append(("query", unit_ptr))
    want_mode = 2 if defect == "wrong_mode_check" else 3
    want_out = 1 if defect == "wrong_out_check" else 2
    if unit_ptr != 0 and mode == want_mode and query_out == want_out:
        events.append(("stat", unit_ptr, 0xC, 0))
        if defect == "logical_shift":
            eax = (stat_val & 0xFFFFFFFF) >> 1
        elif defect == "no_shift":
            eax = stat_val & 0xFFFFFFFF
        else:
            eax = (s32(stat_val) >> 1) & 0xFFFFFFFF
        aid = 0xE1 if defect == "wrong_apply_id" else 0xC3
        events.append(("apply", eax, unit_ptr, aid))
    return tuple(events)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x4AD890)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    unit_buf = machine.alloc(0x40)
    state = {"events": [], "qout": 0, "sval": 0}

    def on_query(e):
        state["events"].append(("query", e.arg(0)))
        e.w32(e.arg(1), state["qout"])
        e.w32(e.arg(2), 0)
        return 0

    def on_stat(e):
        state["events"].append(("stat", e.arg(0), e.arg(1), e.arg(2)))
        return state["sval"]

    def on_apply(e):
        state["events"].append(("apply", e.mu.reg_read(UC_X86_REG_EAX), e.arg(0), e.arg(1)))
        return 0

    machine.hook(FN_QUERY, on_query, 3)
    machine.hook(STAT_VAL, on_stat, 3)
    machine.hook(FN_APPLY, on_apply, 2)

    rng = random.Random(args.seed)
    cases = [
        (unit_buf, 3, 0, 2, 20),
        (0, 3, 1, 2, 20),
        (unit_buf, 2, 1, 2, 20),
        (unit_buf, 3, 1, 1, 20),
        (unit_buf, 3, 1, 2, 0xFFFFFFFE),
        (unit_buf, 3, 1, 2, 42),
    ]
    for _ in range(args.count):
        u = unit_buf if rng.random() < 0.85 else 0
        cases.append((u, rng.choice((0, 2, 3, 3)), rng.choice((0, 1, 2)), rng.choice((0, 1, 2, 2)), rng.getrandbits(32)))

    actuals = []
    for u, mode, flag, qout, sval in cases:
        machine.w32(unit_buf + 0x10, mode)
        state["events"].clear()
        state["qout"] = qout
        state["sval"] = sval
        machine.call(FUNC, flag, ecx=u, limit=CALL_LIMIT)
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
