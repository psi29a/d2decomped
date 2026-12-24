#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_0058d240: Objects_InitFn72_AncientsAltar recording altar GUID and applying quest mode.

    cd tools/emu && .venv/bin/python objects_init_fn72_ancients_altar.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 0058d240
"""

import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x0058D240
GET_QUEST = 0x00543640
APPLY_MODE = 0x00624690
QUEST_ID = 0x23
CALL_LIMIT = 20000

CLAIMS = (
    "wrong_quest_id",
    "skip_null_quest_check",
    "wrong_null_obj_guid",
    "wrong_guid_offset",
    "swap_apply_args",
    "skip_apply_call",
)


def model(
    game_ptr,
    has_quest,
    has_obj,
    obj_guid,
    qdata_4c,
    init_50,
    obj_addr,
    defect=None,
):
    qid = 0x22 if defect == "wrong_quest_id" else QUEST_ID
    events = [("quest", game_ptr, qid)]
    if not has_quest and defect != "skip_null_quest_check":
        return (qdata_4c, init_50, tuple(events))
    guid = obj_guid if has_obj else (0 if defect == "wrong_null_obj_guid" else 0xFFFFFFFF)
    out_4c = guid if defect == "wrong_guid_offset" else qdata_4c
    out_50 = init_50 if defect == "wrong_guid_offset" else guid
    if defect != "skip_apply_call":
        o_ptr = obj_addr if has_obj else 0
        if defect == "swap_apply_args":
            events.append(("apply", qdata_4c, o_ptr))
        else:
            events.append(("apply", o_ptr, qdata_4c))
    return (out_4c, out_50, tuple(events))


def fixed_cases():
    return [
        (0x1000, False, True, 0x77, 2, 0xAAAA),
        (0x1000, True, False, 0x77, 3, 0xBBBB),
        (0x1000, True, True, 0x1234, 4, 0xCCCC),
        (0x2000, True, True, 0, 1, 0xDDDD),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    for _ in range(count):
        cases.append((
            rng.randint(1, 0x7FFFFFFF),
            rng.choice((False, True, True)),
            rng.choice((False, True, True)),
            rng.getrandbits(32),
            rng.randint(0, 10),
            rng.getrandbits(32),
        ))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x58D240)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    init_arg = machine.alloc(0x20)
    quest = machine.alloc(0x30)
    qdata = machine.alloc(0x80)
    obj = machine.alloc(0x20)
    init_arg_view = machine.view("init_ctx", init_arg)
    quest_view = machine.view("quest_record", quest)
    qdata_view = machine.view("quest_data_act5", qdata)
    obj_view = machine.view("unit", obj)
    quest_view.data = qdata
    state = {"events": [], "has_quest": False}

    def on_quest(e):
        state["events"].append((
            "quest",
            e.mu.reg_read(UC_X86_REG_ECX),
            e.mu.reg_read(UC_X86_REG_EDX),
        ))
        return quest if state["has_quest"] else 0

    def on_apply(e):
        state["events"].append(("apply", e.arg(0), e.arg(1)))
        return 0

    machine.hook(GET_QUEST, on_quest, 0)
    machine.hook(APPLY_MODE, on_apply, 2)

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for c in cases:
        game_ptr, has_quest, has_obj, obj_guid, qdata_4c, init_50 = c
        init_arg_view.game = game_ptr
        init_arg_view.obj = obj if has_obj else 0
        obj_view.id = obj_guid
        qdata_view.altar_mode = qdata_4c
        qdata_view.altar_guid = init_50
        state["events"].clear()
        state["has_quest"] = has_quest
        machine.call(FUNC, ecx=init_arg, limit=CALL_LIMIT)
        actuals.append((
            qdata_view.altar_mode,
            qdata_view.altar_guid,
            tuple(state["events"]),
        ))

    for idx, (c, act) in enumerate(zip(cases, actuals, strict=True)):
        exp = model(*c, obj)
        assert act == exp, f"case {idx} mismatch: actual={act} expected={exp}"

    if args.mutation_check:
        for defect in CLAIMS:
            caught = any(
                act != model(*c, obj, defect=defect)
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
