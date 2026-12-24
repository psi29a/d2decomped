#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_00541de0: Find or add an inactive-list node for a room's coordinates and act.

    cd tools/emu && .venv/bin/python inactive_node_find_or_add_for_room.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 00541de0
"""

import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EBX

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x00541DE0
ROOM_COORDS = 0x00619730
ROOM_LEVEL_ID = 0x0061A1B0
LEVEL_ACT_INDEX = 0x006427F0
INACTIVE_NODE_FIND_OR_ADD = 0x00541D20
CALL_LIMIT = 20000

CLAIMS = (
    "wrong_rect_x_ebx",
    "wrong_rect_y_arg",
    "no_act_byte_mask",
    "wrong_create_arg",
    "skip_level_lookup",
    "wrong_return_val",
)


def fixed_cases():
    return [
        (0x1000, 0, 10, 20, 1, 0x00000000, 0x2000),
        (0x1004, 1, 0x111, 0x222, 40, 0xABCDEF02, 0x3000),
        (0x1008, 1, 0xFFFFFFFF, 0x80000000, 109, 0x12345604, 0),
        (0x100C, 0, 5, 9, 75, 0xFF000003, 0x4444),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    return [
        (
            rng.getrandbits(32),
            rng.randint(0, 1),
            rng.getrandbits(32),
            rng.getrandbits(32),
            rng.getrandbits(32),
            rng.getrandbits(32),
            rng.getrandbits(32),
        )
        for _ in range(count)
    ]


def model(game, create, rx, ry, level_id, act_raw, node_ret, defect=None):
    events = [("coords", True)]
    if defect != "skip_level_lookup":
        events.append(("level", True))
        events.append(("act", level_id & 0xFFFFFFFF))
    act_arg = (act_raw & 0xFFFFFFFF) if defect == "no_act_byte_mask" else (act_raw & 0xFF)
    x_arg = (ry & 0xFFFFFFFF) if defect == "wrong_rect_x_ebx" else (rx & 0xFFFFFFFF)
    y_arg = (rx & 0xFFFFFFFF) if defect == "wrong_rect_y_arg" else (ry & 0xFFFFFFFF)
    c_arg = (create ^ 1) if defect == "wrong_create_arg" else (create & 0xFFFFFFFF)
    events.append(("find_or_add", x_arg, game & 0xFFFFFFFF, act_arg, y_arg, c_arg))
    ret = ((node_ret + 1) & 0xFFFFFFFF) if defect == "wrong_return_val" else (node_ret & 0xFFFFFFFF)
    return (ret, tuple(events))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x541DE0)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    room = machine.alloc(0x40)
    state = {"events": [], "rx": 0, "ry": 0, "level_id": 0, "act_raw": 0, "node_ret": 0}

    def on_coords(e):
        r_arg = e.arg(0)
        rect = e.arg(1)
        e.w32(rect, state["rx"])
        e.w32(rect + 4, state["ry"])
        state["events"].append(("coords", r_arg == room))
        return 0

    def on_level(e):
        state["events"].append(("level", e.arg(0) == room))
        return state["level_id"]

    def on_act(e):
        state["events"].append(("act", e.arg(0)))
        return state["act_raw"]

    def on_find(e):
        ebx = e.mu.reg_read(UC_X86_REG_EBX)
        state["events"].append(("find_or_add", ebx, e.arg(0), e.arg(1), e.arg(2), e.arg(3)))
        return state["node_ret"]

    machine.hook(ROOM_COORDS, on_coords, 2)
    machine.hook(ROOM_LEVEL_ID, on_level, 1)
    machine.hook(LEVEL_ACT_INDEX, on_act, 1)
    machine.hook(INACTIVE_NODE_FIND_OR_ADD, on_find, 4)

    cases = fixed_cases() + gen_cases(args.count, args.seed)
    actuals = []
    for game, create, rx, ry, level_id, act_raw, node_ret in cases:
        state["events"].clear()
        state["rx"] = rx
        state["ry"] = ry
        state["level_id"] = level_id
        state["act_raw"] = act_raw
        state["node_ret"] = node_ret
        ret = machine.call(FUNC, game, create, regs={"esi": room}, limit=CALL_LIMIT)
        actuals.append((ret, tuple(state["events"])))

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
