#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_0044dce0: Unregister the three fixed message-handler tables on the main window.

    cd tools/emu && .venv/bin/python handler_tables_remove.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 0044dce0
"""

import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x0044DCE0
GET_HWND = 0x004F59A0
REMOVE_TABLE = 0x00451E10
PAIRS = (
    (1, 0x0070F2C4),
    (2, 0x0070F348),
    (2, 0x0070F360),
)
CALL_LIMIT = 20000

CLAIMS = (
    "wrong_first_count",
    "wrong_second_count",
    "wrong_first_table",
    "wrong_second_table",
    "wrong_third_table",
    "skip_third_call",
)


def model(hwnds, defect=None):
    pairs = list(PAIRS)
    if defect == "wrong_first_count":
        pairs[0] = (2, pairs[0][1])
    elif defect == "wrong_second_count":
        pairs[1] = (1, pairs[1][1])
    elif defect == "wrong_first_table":
        pairs[0] = (pairs[0][0], 0x0070F348)
    elif defect == "wrong_second_table":
        pairs[1] = (pairs[1][0], 0x0070F360)
    elif defect == "wrong_third_table":
        pairs[2] = (pairs[2][0], 0x0070F2C4)
    elif defect == "skip_third_call":
        pairs = pairs[:2]
    events = []
    for idx, (cnt, tbl) in enumerate(pairs):
        events.append(("get_hwnd",))
        events.append(("remove", hwnds[idx], tbl, cnt))
    return tuple(events)


def fixed_cases():
    return [
        (0x1001, 0x1002, 0x1003),
        (0xABCD0001, 0xABCD0002, 0xABCD0003),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    for _ in range(count):
        cases.append((
            rng.randint(1, 0x7FFFFFFF),
            rng.randint(1, 0x7FFFFFFF),
            rng.randint(1, 0x7FFFFFFF),
        ))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x44DCE0)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    state = {"events": [], "hwnds": (), "idx": 0}

    def on_get_hwnd(_e):
        state["events"].append(("get_hwnd",))
        h = state["hwnds"][state["idx"]]
        state["idx"] += 1
        return h

    def on_remove(e):
        state["events"].append((
            "remove",
            e.mu.reg_read(UC_X86_REG_ECX),
            e.mu.reg_read(UC_X86_REG_EDX),
            e.arg(0),
        ))
        return 0

    machine.hook(GET_HWND, on_get_hwnd, 0)
    machine.hook(REMOVE_TABLE, on_remove, 1)

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for hwnds in cases:
        state["events"].clear()
        state["hwnds"] = hwnds
        state["idx"] = 0
        machine.call(FUNC, limit=CALL_LIMIT)
        actuals.append(tuple(state["events"]))

    for idx, (c, act) in enumerate(zip(cases, actuals, strict=True)):
        exp = model(c)
        assert act == exp, f"case {idx} mismatch: actual={act} expected={exp}"

    if args.mutation_check:
        for defect in CLAIMS:
            caught = any(
                act != model(c, defect=defect)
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
