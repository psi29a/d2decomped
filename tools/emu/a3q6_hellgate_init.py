#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_005bcbf0: Act 3 Q6 hellgate object InitFn 44.

    cd tools/emu && .venv/bin/python a3q6_hellgate_init.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 005bcbf0
"""

import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x005BCBF0
QUEST_GET = 0x00543640
ROOM_LEVEL_ID = 0x0061A1B0
SET_MODE = 0x00624690
QUEST_ID = 0x14
LVL_ACT4 = 0x68
CALL_LIMIT = 20000

CLAIMS = (
    "wrong_quest_id",
    "wrong_level_const",
    "wrong_act4_mode",
    "skip_flag_byte",
    "wrong_null_obj_id",
    "touch_qdata_on_act4",
)


def model(has_quest, level_id, has_obj, obj_id, mode, room_ptr, defect=None):
    qid = QUEST_ID + 1 if defect == "wrong_quest_id" else QUEST_ID
    events = [("quest_get", qid), ("level_id", room_ptr)]
    tgt_lvl = LVL_ACT4 + 1 if defect == "wrong_level_const" else LVL_ACT4
    if level_id == tgt_lvl:
        m = 1 if defect == "wrong_act4_mode" else 2
        events.append(("set_mode", has_obj, m))
        flag = 1 if defect == "touch_qdata_on_act4" else 0
        return (flag, 0x55555555, tuple(events))
    if not has_quest:
        return (0, 0x55555555, tuple(events))
    flag = 0 if defect == "skip_flag_byte" else 1
    saved_id = (0 if defect == "wrong_null_obj_id" else 0xFFFFFFFF) if not has_obj else obj_id
    events.append(("set_mode", has_obj, mode))
    return (flag, saved_id, tuple(events))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x5BCBF0)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    ctx = machine.alloc(0x40)
    game = machine.alloc(0x40)
    obj = machine.alloc(0x40)
    quest = machine.alloc(0x40)
    qdata = machine.alloc(0x40)
    machine.w32(quest + 0x18, qdata)
    machine.w32(ctx, game)

    state = {"events": [], "has_quest": True, "level_id": 0}

    def on_quest_get(e):
        assert e.mu.reg_read(UC_X86_REG_ECX) == game
        state["events"].append(("quest_get", e.mu.reg_read(UC_X86_REG_EDX)))
        return quest if state["has_quest"] else 0

    def on_level_id(e):
        state["events"].append(("level_id", e.arg(0)))
        return state["level_id"]

    def on_set_mode(e):
        state["events"].append(("set_mode", e.arg(0) == obj, e.arg(1)))
        return 0

    machine.hook(QUEST_GET, on_quest_get, 0)
    machine.hook(ROOM_LEVEL_ID, on_level_id, 1)
    machine.hook(SET_MODE, on_set_mode, 2)

    rng = random.Random(args.seed)
    cases = [
        (True, LVL_ACT4, True, 0x111, 0, 0xAAAA),
        (False, LVL_ACT4, True, 0x222, 1, 0xBBBB),
        (False, 0x66, True, 0x333, 1, 0xCCCC),
        (True, 0x66, False, 0, 1, 0xDDDD),
        (True, 0x66, True, 0x444, 3, 0xEEEE),
    ]
    for _ in range(args.count):
        cases.append((
            rng.choice((False, True, True)),
            rng.choice((LVL_ACT4, 0x66, 0x67, 0x69)),
            rng.choice((False, True, True)),
            rng.getrandbits(32),
            rng.choice((0, 1, 2, 3)),
            rng.getrandbits(32),
        ))

    actuals = []
    for hq, lid, ho, oid, mode, rptr in cases:
        machine.w32(ctx + 4, obj if ho else 0)
        machine.w32(ctx + 8, rptr)
        machine.w32(obj + 0xC, oid)
        machine.mu.mem_write(qdata + 1, b"\x00")
        machine.w32(qdata + 4, 0x55555555)
        machine.w32(qdata + 0xC, mode)
        state["events"].clear()
        state["has_quest"] = hq
        state["level_id"] = lid
        machine.call(FUNC, ecx=ctx, limit=CALL_LIMIT)
        flag = machine.read(qdata + 1, 1)[0]
        saved_id = machine.r32(qdata + 4)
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
