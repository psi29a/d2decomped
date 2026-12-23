#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_0061b320: Room depth-3 callback loading DT1 list, preset units, and depth transition.

    cd tools/emu && .venv/bin/python room_depth3_load.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 0061b320
"""

import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_ECX

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x0061B320
LOAD_DT1 = 0x0066F240
LOAD_PRESET = 0x00667890
SET_DEPTH = 0x0061B210
FLAG_DT1 = 0x01000000
FLAG_PRESET = 0x02000000
CALL_LIMIT = 20000

CLAIMS = (
    "skip_dt1_flag_check",
    "wrong_dt1_flag_mask",
    "skip_preset_type_check",
    "skip_preset_flag_check",
    "strict_depth_ge_3",
    "signed_depth_compare",
)


def model(room_addr, flags, room_type, depth_byte, defect=None):
    events = []
    dt1_mask = FLAG_PRESET if defect == "wrong_dt1_flag_mask" else FLAG_DT1
    if defect == "skip_dt1_flag_check" or (flags & dt1_mask) == 0:
        events.append(("dt1", room_addr))
    type_ok = True if defect == "skip_preset_type_check" else (room_type == 2)
    flag_ok = True if defect == "skip_preset_flag_check" else ((flags & FLAG_PRESET) == 0)
    if type_ok and flag_ok:
        events.append(("preset", room_addr))
    d = depth_byte & 0xFF
    if defect == "signed_depth_compare":
        d_s = d - 256 if d >= 128 else d
        do_depth = d_s > 3
    elif defect == "strict_depth_ge_3":
        do_depth = d >= 3
    else:
        do_depth = d > 3
    if do_depth:
        events.append(("depth", room_addr, 3))
    return tuple(events)


def fixed_cases():
    return [
        (0, 2, 4),
        (FLAG_DT1, 2, 3),
        (FLAG_PRESET, 2, 2),
        (FLAG_DT1 | FLAG_PRESET, 2, 0x80),
        (0, 1, 5),
        (0, 2, 3),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    for _ in range(count):
        flags = rng.choice((0, FLAG_DT1, FLAG_PRESET, FLAG_DT1 | FLAG_PRESET, 0xFF0000FF))
        rtype = rng.choice((0, 1, 2, 2, 3))
        depth = rng.choice((0, 2, 3, 4, 7, 0x80, 0xFF))
        cases.append((flags, rtype, depth))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x61B320)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    room = machine.alloc(0x80)
    room_view = machine.view("room", room)
    events = []

    def on_dt1(e):
        events.append(("dt1", e.mu.reg_read(UC_X86_REG_ECX)))
        return 0

    def on_preset(e):
        events.append(("preset", e.mu.reg_read(UC_X86_REG_ECX)))
        return 0

    def on_depth(e):
        events.append((
            "depth",
            e.mu.reg_read(UC_X86_REG_EAX),
            e.mu.reg_read(UC_X86_REG_EBX) & 0xFF,
        ))
        return 0

    machine.hook(LOAD_DT1, on_dt1, 0)
    machine.hook(LOAD_PRESET, on_preset, 0)
    machine.hook(SET_DEPTH, on_depth, 0)

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for flags, rtype, depth in cases:
        room_view.mask = flags
        room_view.type = rtype
        room_view.status = depth & 0xFF
        events.clear()
        machine.call(FUNC, ecx=room, limit=CALL_LIMIT)
        actuals.append(tuple(events))

    for idx, (c, act) in enumerate(zip(cases, actuals, strict=True)):
        exp = model(room, *c)
        assert act == exp, f"case {idx} mismatch: actual={act} expected={exp}"

    if args.mutation_check:
        for defect in CLAIMS:
            caught = any(
                act != model(room, *c, defect=defect)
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
