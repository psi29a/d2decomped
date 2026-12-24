#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_0046c720: Find the nearest live player across the 8 client slots.

    cd tools/emu && .venv/bin/python critter_nearest_live_player.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 0046c720
"""

import argparse
import hashlib
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x0046C720
G_PLAYERS = 0x007A7470
FN_DIST = 0x006416D0
CALL_LIMIT = 50000

CLAIMS = (
    "only_seven_slots",
    "allow_mode_zero",
    "allow_mode_twelve",
    "use_le_instead_of_lt",
    "dont_update_best_dist",
    "swap_dist_args",
)


def s32(v):
    v &= 0xFFFFFFFF
    return v - 0x100000000 if (v & 0x80000000) else v


def fixed_cases():
    # Each slot: None or (mode, dist)
    return [
        (0x11110000, 100, [None] * 8),
        (0x11110000, 100, [(0, 1), (0x0C, 2), (1, 50), (2, 50), None, None, None, (3, 10)]),
        (0x22220000, 20, [(1, 20), (1, 25), None, None, None, None, None, (5, 19)]),
        (0x33330000, 50, [(1, 40), (1, 30), (1, 30), (1, 10), (0, 1), (0x0C, 1), None, None]),
        (0x44440000, 20, [(1, 20), None, None, None, None, None, None, None]),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = []
    for _ in range(count):
        unit = rng.getrandbits(32)
        init_d = rng.randint(5, 200)
        slots = []
        for _ in range(8):
            if rng.random() < 0.25:
                slots.append(None)
            else:
                mode = rng.choice((0, 1, 2, 5, 0x0C, 0x11))
                dist = rng.randint(-10, 250)
                slots.append((mode, dist))
        cases.append((unit, init_d, slots))
    return cases


def model(unit, init_d, slots, slot_addrs, defect=None):
    best_ptr = 0
    best_d = s32(init_d)
    calls = []
    limit = 7 if defect == "only_seven_slots" else 8
    for i in range(limit):
        entry = slots[i]
        if entry is None:
            continue
        mode, dist = entry
        if mode == 0 and defect != "allow_mode_zero":
            continue
        if mode == 0x0C and defect != "allow_mode_twelve":
            continue
        p = slot_addrs[i]
        if defect == "swap_dist_args":
            calls.append((p, unit & 0xFFFFFFFF))
        else:
            calls.append((unit & 0xFFFFFFFF, p))
        d = s32(dist)
        better = (d <= best_d) if defect == "use_le_instead_of_lt" else (d < best_d)
        if better:
            best_ptr = p
            if defect != "dont_update_best_dist":
                best_d = d
    return (best_ptr, best_d & 0xFFFFFFFF, tuple(calls))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x46C720)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    slot_addrs = [machine.alloc(0x20) for _ in range(8)]
    dist_ptr = machine.alloc(8)
    state = {"calls": [], "dists": {}}

    def on_dist(e):
        u_arg = e.arg(0)
        p_arg = e.arg(1)
        state["calls"].append((u_arg, p_arg))
        return state["dists"][p_arg] & 0xFFFFFFFF

    machine.hook(FN_DIST, on_dist, 2)

    cases = fixed_cases() + gen_cases(args.count, args.seed)
    actuals = []
    for unit, init_d, slots in cases:
        state["calls"].clear()
        state["dists"].clear()
        machine.w32(dist_ptr, init_d)
        for i, entry in enumerate(slots):
            if entry is None:
                machine.w32(G_PLAYERS + i * 4, 0)
            else:
                mode, dist = entry
                p = slot_addrs[i]
                machine.w32(p + 0x10, mode)
                machine.w32(G_PLAYERS + i * 4, p)
                state["dists"][p] = dist
        eax = machine.call(FUNC, unit, regs={"edi": dist_ptr}, limit=CALL_LIMIT)
        actuals.append((eax & 0xFFFFFFFF, machine.r32(dist_ptr), tuple(state["calls"])))

    for idx, (c, act) in enumerate(zip(cases, actuals, strict=True)):
        exp = model(*c, slot_addrs)
        assert act == exp, f"case {idx} mismatch: actual={act} expected={exp}"

    if args.mutation_check:
        for defect in CLAIMS:
            caught = any(
                act != model(*c, slot_addrs, defect=defect)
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
