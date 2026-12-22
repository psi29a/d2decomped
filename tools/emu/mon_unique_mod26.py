#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_004acd70: Monster unique mod 26 callback (state 0xb8).

    cd tools/emu && .venv/bin/python mon_unique_mod26.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 004acd70
"""

import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x004ACD70
FN_CREATE = 0x00647280
FN_GET = 0x006439F0
FN_APPLY = 0x00644340
SRC_FILE = 0x006DA4B0
CALL_LIMIT = 20000

CLAIMS = (
    "ignore_flag_zero",
    "wrong_state_id",
    "wrong_line",
    "wrong_apply_val",
    "skip_apply",
    "skip_create",
)


def model(unit, flag, get_ret, defect=None):
    events = []
    if flag != 0 or defect == "ignore_flag_zero":
        state_id = 0xB9 if defect == "wrong_state_id" else 0xB8
        line = 0x158 if defect == "wrong_line" else 0x157
        if defect != "skip_create":
            events.append(("create", unit, state_id, 1, 1, SRC_FILE, line))
        events.append(("get", unit, state_id))
        if defect != "skip_apply":
            val = 5 if defect == "wrong_apply_val" else 4
            events.append(("apply", get_ret & 0xFFFFFFFF, val))
    return tuple(events)


def fixed_cases():
    return [
        (0x1000, 0, 0xAAAA),
        (0x1000, 1, 0xBBBB),
        (0x2000, 0xFFFFFFFF, 0),
        (0, 1, 0x12345678),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    for _ in range(count):
        cases.append((rng.getrandbits(32), rng.choice((0, 1, 2, rng.getrandbits(32))), rng.getrandbits(32)))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x4ACD70)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    state = {"events": [], "get_ret": 0}

    def on_create(e):
        state["events"].append(("create", e.arg(0), e.arg(1), e.arg(2), e.arg(3), e.arg(4), e.arg(5)))
        return 0

    def on_get(e):
        state["events"].append(("get", e.mu.reg_read(UC_X86_REG_ECX), e.mu.reg_read(UC_X86_REG_EDX)))
        return state["get_ret"]

    def on_apply(e):
        state["events"].append(("apply", e.arg(0), e.arg(1)))
        return 0

    machine.hook(FN_CREATE, on_create, 6)
    machine.hook(FN_GET, on_get, 0)
    machine.hook(FN_APPLY, on_apply, 2)

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for unit, flag, get_ret in cases:
        state["events"].clear()
        state["get_ret"] = get_ret
        machine.call(FUNC, flag, ecx=unit, limit=CALL_LIMIT)
        actuals.append(tuple(state["events"]))

    for idx, ((u, f, g), act) in enumerate(zip(cases, actuals, strict=True)):
        exp = model(u, f, g)
        assert act == exp, f"case {idx} mismatch: actual={act} expected={exp}"

    if args.mutation_check:
        for defect in CLAIMS:
            caught = any(
                act != model(u, f, g, defect=defect)
                for (u, f, g), act in zip(cases, actuals, strict=True)
            )
            assert caught, f"mutation not caught: {defect}"

    print(
        f"OK: {len(cases)} cases, {len(CLAIMS)} mutations"
        if args.mutation_check
        else f"OK: {len(cases)} cases"
    )


if __name__ == "__main__":
    main()
