#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_00594700: Append a GUID to list A or list B in the Act 1 Quest 4 data block.

    cd tools/emu && .venv/bin/python a1q4_guid_list_append.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 00594700
"""

import argparse
import hashlib
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x00594700
CAP = 0x0C
OFF_A_COUNT = 0x30
OFF_B_BASE = 0x34
OFF_B_COUNT = 0x64
CALL_LIMIT = 20000

CLAIMS = (
    "swap_list_selector",
    "wrong_list_b_offset",
    "wrong_capacity_limit",
    "no_count_increment",
    "signed_count_check",
    "overwrite_when_full",
)


def fixed_cases():
    return [
        (0, 0, 0, 0x11111111),
        (0, 11, 5, 0x22222222),
        (0, 12, 5, 0x33333333),
        (0, 0xFFFF, 0, 0x44444444),
        (1, 0, 0, 0x55555555),
        (1, 4, 11, 0x66666666),
        (1, 4, 12, 0x77777777),
        (2, 0, 0x8000, 0x88888888),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    out = []
    for _ in range(count):
        sel = rng.choice([0, 0, 1, 2, 0xFFFFFFFF])
        ca = rng.choice([0, 1, 5, 11, 12, 13, 0x8000, 0xFFFF])
        cb = rng.choice([0, 1, 5, 11, 12, 13, 0x8000, 0xFFFF])
        guid = rng.getrandbits(32)
        out.append((sel, ca, cb, guid))
    return out


def model(list_sel, count_a, count_b, guid, defect=None):
    arr_a = [0xAA000000 + i for i in range(CAP)]
    arr_b = [0xBB000000 + i for i in range(CAP)]
    ca = count_a & 0xFFFF
    cb = count_b & 0xFFFF
    use_b = (list_sel == 0) if defect == "swap_list_selector" else (list_sel != 0)
    cap = (CAP - 1) if defect == "wrong_capacity_limit" else CAP

    def under_cap(c):
        if defect == "signed_count_check":
            sc = c - 0x10000 if c >= 0x8000 else c
            return sc < cap
        return c < cap

    if use_b:
        if under_cap(cb) or defect == "overwrite_when_full":
            idx = cb % CAP if cb >= CAP else cb
            if defect == "wrong_list_b_offset":
                arr_a[idx] = guid & 0xFFFFFFFF
            else:
                arr_b[idx] = guid & 0xFFFFFFFF
            if defect != "no_count_increment":
                cb = (cb + 1) & 0xFFFF
    else:
        if under_cap(ca) or defect == "overwrite_when_full":
            idx = ca % CAP if ca >= CAP else ca
            arr_a[idx] = guid & 0xFFFFFFFF
            if defect != "no_count_increment":
                ca = (ca + 1) & 0xFFFF

    return (ca, cb, tuple(arr_a), tuple(arr_b))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x594700)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    blk = machine.alloc(0x80)

    cases = fixed_cases() + gen_cases(args.count, args.seed)
    actuals = []
    for list_sel, count_a, count_b, guid in cases:
        for i in range(CAP):
            machine.w32(blk + i * 4, 0xAA000000 + i)
            machine.w32(blk + OFF_B_BASE + i * 4, 0xBB000000 + i)
        machine.w32(blk + OFF_A_COUNT, count_a & 0xFFFF)
        machine.w32(blk + OFF_B_COUNT, count_b & 0xFFFF)
        machine.call(FUNC, list_sel, regs={"eax": blk}, edx=guid, limit=CALL_LIMIT)
        ca = machine.r16(blk + OFF_A_COUNT)
        cb = machine.r16(blk + OFF_B_COUNT)
        arr_a = tuple(machine.r32(blk + i * 4) for i in range(CAP))
        arr_b = tuple(machine.r32(blk + OFF_B_BASE + i * 4) for i in range(CAP))
        actuals.append((ca, cb, arr_a, arr_b))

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
