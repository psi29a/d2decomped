#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_005665b0: Read local date via GetLocalTime into 4 dwords (dow+1, month, day, year).

    cd tools/emu && .venv/bin/python local_date.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 005665b0
"""

import argparse
import hashlib
import random
import struct
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x005665B0
IAT_GET_LOCAL_TIME = 0x006CC1D4
CALL_LIMIT = 5000

CLAIMS = (
    "skip_dow_plus_one",
    "swap_month_day",
    "wrong_year_slot",
    "sign_extend_year",
    "skip_get_local_time",
    "zero_out_array",
)


def s16_u32(v):
    v &= 0xFFFF
    return (v - 0x10000) & 0xFFFFFFFF if (v & 0x8000) else v


def model(year, month, dow, day, defect=None):
    if defect == "zero_out_array":
        return ((0, 0, 0, 0), 1)
    if defect == "skip_get_local_time":
        return ((1, 0, 0, 0), 0)
    d0 = dow if defect == "skip_dow_plus_one" else (dow + 1)
    d1, d2 = (day, month) if defect == "swap_month_day" else (month, day)
    d3 = s16_u32(year) if defect == "sign_extend_year" else year
    if defect == "wrong_year_slot":
        d0, d3 = d3, d0
    return ((d0 & 0xFFFFFFFF, d1 & 0xFFFFFFFF, d2 & 0xFFFFFFFF, d3 & 0xFFFFFFFF), 1)


def fixed_cases():
    return [
        (2026, 12, 2, 22),
        (0x8000, 1, 0, 31),
        (0xFFFF, 6, 6, 15),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    out = list(fixed_cases())
    for _ in range(count):
        out.append((
            rng.getrandbits(16),
            rng.randint(1, 12),
            rng.randint(0, 6),
            rng.randint(1, 31),
        ))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x5665B0)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    out_buf = machine.alloc(0x20)
    state = {"st": (0, 0, 0, 0), "calls": 0}

    def on_get_local_time(e):
        ptr = e.arg(0)
        year, month, dow, day = state["st"]
        e.mu.mem_write(ptr, struct.pack("<8H", year, month, dow, day, 12, 34, 56, 789))
        state["calls"] += 1
        return 0

    slot = emu.STUB + 16 * (len(machine.slots) + 1)
    machine.slots[slot] = ("GetLocalTime", lambda e: (on_get_local_time(e), 1))
    machine.w32(IAT_GET_LOCAL_TIME, slot)

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for c in cases:
        state["st"] = c
        state["calls"] = 0
        machine.call(FUNC, out_buf, limit=CALL_LIMIT)
        vals = tuple(machine.r32(out_buf + i * 4) for i in range(4))
        actuals.append((vals, state["calls"]))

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
