#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_005bcb90: Act 3 Q6 bridge object InitFn 45.

    cd tools/emu && .venv/bin/python a3q6_bridge_init.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 005bcb90
"""

import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x005BCB90
QUEST_GET = 0x00543640
SET_MODE = 0x00624690
SCHED_EVENT = 0x005417D0
QUEST_ID = 0x14
CALL_LIMIT = 20000

CLAIMS = (
    "wrong_quest_id",
    "skip_flag_byte",
    "wrong_null_obj_id",
    "always_schedule",
    "never_schedule",
    "wrong_frame_delay",
)


def model(has_quest, has_obj, obj_id, mode, game_frame, defect=None):
    qid = QUEST_ID + 1 if defect == "wrong_quest_id" else QUEST_ID
    events = [("quest_get", qid)]
    if not has_quest:
        return (None, None, tuple(events))
    flag = 0 if defect == "skip_flag_byte" else 1
    saved_id = (0 if defect == "wrong_null_obj_id" else 0xFFFFFFFF) if not has_obj else obj_id
    events.append(("set_mode", has_obj, mode))
    do_sched = (
        True
        if defect == "always_schedule"
        else (False if defect == "never_schedule" else mode != 2)
    )
    if do_sched:
        delay = 0x18 if defect == "wrong_frame_delay" else 0x14
        events.append(("sched", has_obj, 7, (game_frame + delay) & 0xFFFFFFFF, 0, 0))
    return (flag, saved_id, tuple(events))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x5BCB90)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    ctx = machine.alloc(0x40)
    game = machine.alloc(0x100)
    obj = machine.alloc(0x40)
    quest = machine.alloc(0x40)
    qdata = machine.alloc(0x40)
    machine.w32(quest + 0x18, qdata)
    machine.w32(ctx, game)

    state = {"events": [], "has_quest": True}

    def on_quest_get(e):
        assert e.mu.reg_read(UC_X86_REG_ECX) == game
        state["events"].append(("quest_get", e.mu.reg_read(UC_X86_REG_EDX)))
        return quest if state["has_quest"] else 0

    def on_set_mode(e):
        state["events"].append(("set_mode", e.arg(0) == obj, e.arg(1)))
        return 0

    def on_sched(e):
        assert e.mu.reg_read(UC_X86_REG_ECX) == game
        state["events"].append((
            "sched",
            e.mu.reg_read(UC_X86_REG_EDX) == obj,
            e.arg(0),
            e.arg(1),
            e.arg(2),
            e.arg(3),
        ))
        return 0

    machine.hook(QUEST_GET, on_quest_get, 0)
    machine.hook(SET_MODE, on_set_mode, 2)
    machine.hook(SCHED_EVENT, on_sched, 4)

    rng = random.Random(args.seed)
    cases = [
        (False, True, 0x123, 0, 100),
        (True, False, 0, 0, 100),
        (True, True, 0x456, 0, 200),
        (True, True, 0x789, 2, 300),
        (True, True, 0xABC, 1, 0xFFFFFFF0),
    ]
    for _ in range(args.count):
        cases.append((
            rng.choice((False, True, True, True)),
            rng.choice((False, True, True)),
            rng.getrandbits(32),
            rng.choice((0, 1, 2, 3)),
            rng.getrandbits(32),
        ))

    actuals = []
    for hq, ho, oid, mode, gframe in cases:
        machine.w32(ctx + 4, obj if ho else 0)
        machine.w32(obj + 0xC, oid)
        machine.w32(game + 0xA8, gframe)
        machine.mu.mem_write(qdata + 2, b"\x00")
        machine.w32(qdata + 8, 0x55555555)
        machine.w32(qdata + 0x10, mode)
        state["events"].clear()
        state["has_quest"] = hq
        machine.call(FUNC, ecx=ctx, limit=CALL_LIMIT)
        if hq:
            flag = machine.read(qdata + 2, 1)[0]
            saved_id = machine.r32(qdata + 8)
        else:
            flag, saved_id = None, None
        actuals.append((flag, saved_id, tuple(state["events"])))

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
