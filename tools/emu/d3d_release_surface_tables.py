#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_006b7250: Release and clear both 96-entry Direct3D COM object tables.

    cd tools/emu && .venv/bin/python d3d_release_surface_tables.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 006b7250
"""

import argparse
import hashlib
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x006B7250
TABLE1_ADDR = 0x009712D0
TABLE2_ADDR = 0x00971150
NUM_SLOTS = 96
CALL_LIMIT = 200000

CLAIMS = (
    "skip_table1_release",
    "skip_table2_release",
    "skip_clear_slots",
    "off_by_one_count",
    "swap_release_order",
    "wrong_vtable_slot",
)


def model(t1_indices, t2_indices, obj1_addrs, obj2_addrs, defect=None):
    limit = 95 if defect == "off_by_one_count" else NUM_SLOTS
    s1 = set(t1_indices)
    s2 = set(t2_indices)
    calls = []
    vslot = 4 if defect == "wrong_vtable_slot" else 8
    for i in range(limit):
        pair = (
            [(2, i, obj2_addrs[i]), (1, i, obj1_addrs[i])]
            if defect == "swap_release_order"
            else [(1, i, obj1_addrs[i]), (2, i, obj2_addrs[i])]
        )
        for tbl, idx, ptr in pair:
            if tbl == 1 and idx in s1 and defect != "skip_table1_release":
                calls.append((vslot, ptr))
            if tbl == 2 and idx in s2 and defect != "skip_table2_release":
                calls.append((vslot, ptr))
    if defect == "skip_clear_slots":
        rem1 = tuple(sorted(s1))
        rem2 = tuple(sorted(s2))
    else:
        rem1 = tuple(sorted(i for i in s1 if i >= limit or defect == "skip_table1_release"))
        rem2 = tuple(sorted(i for i in s2 if i >= limit or defect == "skip_table2_release"))
    return (tuple(calls), rem1, rem2)


def fixed_cases():
    return [
        ((), ()),
        ((0, 95), (0, 95)),
        ((0, 1, 50), (0, 2, 95)),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    for _ in range(count):
        n1 = rng.randint(0, 8)
        n2 = rng.randint(0, 8)
        t1 = tuple(sorted(rng.sample(range(NUM_SLOTS), n1)))
        t2 = tuple(sorted(rng.sample(range(NUM_SLOTS), n2)))
        cases.append((t1, t2))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x6B7250)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    vtable = machine.alloc(0x20)
    stub4 = machine.alloc(0x10)
    stub8 = machine.alloc(0x10)
    machine.mu.mem_write(stub4, b"\xc2\x04\x00")
    machine.mu.mem_write(stub8, b"\xc2\x04\x00")
    machine.w32(vtable + 4, stub4)
    machine.w32(vtable + 8, stub8)

    obj_pool = machine.alloc(NUM_SLOTS * 2 * 8)
    obj1_addrs = [obj_pool + i * 8 for i in range(NUM_SLOTS)]
    obj2_addrs = [obj_pool + (NUM_SLOTS + i) * 8 for i in range(NUM_SLOTS)]
    for a in obj1_addrs + obj2_addrs:
        machine.w32(a, vtable)

    state = {"calls": []}

    def h_slot4(e):
        state["calls"].append((4, e.arg(0)))
        return 0

    def h_slot8(e):
        state["calls"].append((8, e.arg(0)))
        return 0

    machine.hook(stub4, h_slot4, 1)
    machine.hook(stub8, h_slot8, 1)

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for t1_indices, t2_indices in cases:
        state["calls"] = []
        s1, s2 = set(t1_indices), set(t2_indices)
        for i in range(NUM_SLOTS):
            machine.w32(TABLE1_ADDR + i * 4, obj1_addrs[i] if i in s1 else 0)
            machine.w32(TABLE2_ADDR + i * 4, obj2_addrs[i] if i in s2 else 0)
        machine.call(FUNC, limit=CALL_LIMIT)
        rem1 = tuple(i for i in range(NUM_SLOTS) if machine.r32(TABLE1_ADDR + i * 4) != 0)
        rem2 = tuple(i for i in range(NUM_SLOTS) if machine.r32(TABLE2_ADDR + i * 4) != 0)
        actuals.append((tuple(state["calls"]), rem1, rem2))

    for idx, (c, act) in enumerate(zip(cases, actuals, strict=True)):
        exp = model(*c, obj1_addrs, obj2_addrs)
        assert act == exp, f"case {idx} mismatch: actual={act} expected={exp}"

    if args.mutation_check:
        for defect in CLAIMS:
            caught = any(
                act != model(*c, obj1_addrs, obj2_addrs, defect=defect)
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
