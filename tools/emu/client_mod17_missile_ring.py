#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_004ad8e0: Client mod 17 slot 3 directional missile ring trigger.

    cd tools/emu && .venv/bin/python client_mod17_missile_ring.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 004ad8e0
"""

import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EAX

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x004AD8E0
UNIT_STAT_VALUE = 0x00625480
RING_SPAWN = 0x004AD6E0
CALL_LIMIT = 20000

CLAIMS = (
    "skip_flag_guard",
    "skip_mode3_guard",
    "reject_null_unit",
    "logical_shift_level",
    "wrong_stat_id",
    "wrong_missile_id",
)


def s32(v):
    v &= 0xFFFFFFFF
    return v - 0x100000000 if (v & 0x80000000) else v


def model(has_unit, mode, flag, stat_ret, unit_addr, defect=None):
    if flag == 0 and defect != "skip_flag_guard":
        return ()
    if not has_unit and defect == "reject_null_unit":
        return ()
    if has_unit and mode == 3 and defect != "skip_mode3_guard":
        return ()
    u = unit_addr if has_unit else 0
    stat_id = 0x0D if defect == "wrong_stat_id" else 0x0C
    lvl = (
        ((stat_ret & 0xFFFFFFFF) >> 1)
        if defect == "logical_shift_level"
        else ((s32(stat_ret) >> 1) & 0xFFFFFFFF)
    )
    mid = 0xE1 if defect == "wrong_missile_id" else 0xC3
    return (
        ("stat", u, stat_id, 0),
        ("ring", u, mid, lvl),
    )


def fixed_cases():
    return [
        (True, 0, 0, 10),
        (True, 3, 1, 10),
        (False, 3, 1, 14),
        (True, 2, 1, 0xFFFFFFFE),
        (True, 1, 5, 25),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    for _ in range(count):
        cases.append((
            rng.choice((False, True, True)),
            rng.choice((0, 1, 2, 3, 4)),
            rng.choice((0, 1, 2, 0xFFFFFFFF)),
            rng.getrandbits(32),
        ))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x4AD8E0)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    unit = machine.alloc(0x40)
    state = {"events": [], "stat_ret": 0}

    def on_stat(e):
        state["events"].append(("stat", e.arg(0), e.arg(1), e.arg(2)))
        return state["stat_ret"]

    def on_ring(e):
        state["events"].append((
            "ring",
            e.arg(0),
            e.arg(1),
            e.mu.reg_read(UC_X86_REG_EAX) & 0xFFFFFFFF,
        ))
        return 0

    machine.hook(UNIT_STAT_VALUE, on_stat, 3)
    machine.hook(RING_SPAWN, on_ring, 2)

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for has_unit, mode, flag, stat_ret in cases:
        machine.w32(unit + 0x10, mode)
        state["events"].clear()
        state["stat_ret"] = stat_ret & 0xFFFFFFFF
        machine.call(FUNC, flag & 0xFFFFFFFF, ecx=(unit if has_unit else 0), limit=CALL_LIMIT)
        actuals.append(tuple(state["events"]))

    for idx, (c, act) in enumerate(zip(cases, actuals, strict=True)):
        exp = model(*c, unit)
        assert act == exp, f"case {idx} mismatch: actual={act} expected={exp}"

    if args.mutation_check:
        for defect in CLAIMS:
            caught = any(
                act != model(*c, unit, defect=defect)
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
