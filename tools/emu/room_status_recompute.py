#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_0061b4f0: Recompute room status byte (+0x44) from shallowest nonzero counter (+0x0c..+0x12).

    cd tools/emu && .venv/bin/python room_status_recompute.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 0061b4f0
"""

import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_EBX

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x0061B4F0
STATUS_CB = 0x0061B210
CALL_LIMIT = 5000

CLAIMS = (
    "skip_early_exit",
    "off_by_one_status_bound",
    "skip_callback",
    "pick_last_nonzero",
    "default_status_3_not_4",
    "skip_status_write",
)


def model(cur_status, counts, defect=None):
    # counts is 5 u16s (indices 0..3 real, index 4 extra for off_by_one_status_bound)
    bound_ok = (cur_status <= 4) if defect == "off_by_one_status_bound" else (cur_status < 4)
    if defect != "skip_early_exit" and bound_ok and counts[cur_status] != 0:
        return (cur_status, ())
    if defect == "pick_last_nonzero":
        found = 4
        for i in range(4):
            if counts[i] != 0:
                found = i
    else:
        found = 3 if defect == "default_status_3_not_4" else 4
        for i in range(4):
            if counts[i] != 0:
                found = i
                break
    events = () if defect == "skip_callback" else (("cb", found),)
    out_status = cur_status if defect == "skip_status_write" else found
    return (out_status, events)


def fixed_cases():
    return [
        (1, (0, 3, 2, 0, 0)),
        (4, (0, 0, 0, 0, 5)),
        (0, (0, 2, 4, 0, 0)),
        (2, (0, 0, 0, 0, 0)),
        (5, (0, 0, 1, 7, 0)),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    out = list(fixed_cases())
    for _ in range(count):
        cur = rng.choice((0, 1, 2, 3, 4, 5, 0xFF))
        c = tuple(rng.choice((0, 0, 1, rng.randint(1, 0xFFFF))) for _ in range(5))
        out.append((cur, c))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x61B4F0)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    room = machine.alloc(0x60)
    room_view = machine.view("room", room)
    state = {"events": []}

    def on_cb(e):
        eax = e.mu.reg_read(UC_X86_REG_EAX)
        assert eax == room, f"unexpected room ptr {eax:#x}"
        bl = e.mu.reg_read(UC_X86_REG_EBX) & 0xFF
        state["events"].append(("cb", bl))
        return eax

    machine.hook(STATUS_CB, on_cb, 0)

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for cur_status, counts in cases:
        state["events"].clear()
        room_view.status = cur_status
        room_view.counter_0 = counts[0]
        room_view.counter_1 = counts[1]
        room_view.counter_2 = counts[2]
        room_view.counter_3 = counts[3]
        room_view.counter_4 = counts[4]
        machine.call(FUNC, regs={"eax": room}, limit=CALL_LIMIT)
        out_status = room_view.status
        actuals.append((out_status, tuple(state["events"])))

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
