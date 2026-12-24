#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_0059da10: Q14_OperateStairsToTombs gating TakeStairs on quest state and walk mode.

    cd tools/emu && .venv/bin/python q14_operate_stairs_to_tombs.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 0059da10
"""

import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x0059DA10
GET_QUEST = 0x00543640
TAKE_STAIRS = 0x0059D9D0
QUEST_ID = 0x0D
CALL_LIMIT = 20000

CLAIMS = (
    "wrong_quest_id",
    "skip_quest_active_check",
    "invert_qdata_flag_check",
    "skip_null_unit_check",
    "wrong_walk_mode",
    "return_one_instead_of_zero",
)


def model(
    game_ptr,
    has_quest,
    q_active,
    qdata_flag,
    has_unit,
    unit_mode,
    op_addr,
    defect=None,
):
    qid = 0x0E if defect == "wrong_quest_id" else QUEST_ID
    events = [("quest", game_ptr, qid)]
    ret = 1 if defect == "return_one_instead_of_zero" else 0
    if has_quest:
        active_hit = True if defect == "skip_quest_active_check" else (q_active == 1)
        if active_hit:
            blocked = (qdata_flag != 0) if defect == "invert_qdata_flag_check" else (qdata_flag == 0)
            if blocked:
                return (ret, tuple(events))
    want_mode = 1 if defect == "wrong_walk_mode" else 2
    if (has_unit or defect == "skip_null_unit_check") and unit_mode == want_mode:
        events.append(("stairs", op_addr))
    return (ret, tuple(events))


def fixed_cases():
    return [
        (0x1000, False, 0, 0, True, 2),
        (0x1000, True, 1, 0, True, 2),
        (0x1000, True, 1, 1, True, 2),
        (0x1000, True, 0, 0, True, 2),
        (0x1000, True, 1, 1, False, 2),
        (0x1000, True, 1, 1, True, 1),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    for _ in range(count):
        cases.append((
            rng.randint(1, 0x7FFFFFFF),
            rng.choice((False, True, True)),
            rng.choice((0, 1, 2)),
            rng.choice((0, 1, 2)),
            rng.choice((False, True, True)),
            rng.choice((0, 1, 2, 2, 3)),
        ))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x59DA10)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    op_arg = machine.alloc(0x20)
    quest = machine.alloc(0x30)
    qdata = machine.alloc(0x30)
    unit = machine.alloc(0x30)
    op_arg_view = machine.view("init_ctx", op_arg)
    quest_view = machine.view("quest_record", quest)
    qdata_view = machine.view("quest_data", qdata)
    unit_view = machine.view("unit", unit)
    quest_view.data = qdata
    state = {"events": [], "has_quest": False}

    def on_quest(e):
        state["events"].append((
            "quest",
            e.mu.reg_read(UC_X86_REG_ECX),
            e.mu.reg_read(UC_X86_REG_EDX),
        ))
        return quest if state["has_quest"] else 0

    def on_stairs(e):
        state["events"].append(("stairs", e.mu.reg_read(UC_X86_REG_ECX)))
        return 0

    machine.hook(GET_QUEST, on_quest, 0)
    machine.hook(TAKE_STAIRS, on_stairs, 0)

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for c in cases:
        game_ptr, has_quest, q_active, qdata_flag, has_unit, unit_mode = c
        op_arg_view.game = game_ptr
        op_arg_view.obj = unit if has_unit else 0
        quest_view.open = q_active & 0xFF
        qdata_view.q14_stairs_open = qdata_flag & 0xFF
        unit_view.mode = unit_mode
        state["events"].clear()
        state["has_quest"] = has_quest
        eax = machine.call(FUNC, ecx=op_arg, limit=CALL_LIMIT)
        actuals.append((eax & 0xFFFFFFFF, tuple(state["events"])))

    for idx, (c, act) in enumerate(zip(cases, actuals, strict=True)):
        exp = model(*c, op_arg)
        assert act == exp, f"case {idx} mismatch: actual={act} expected={exp}"

    if args.mutation_check:
        for defect in CLAIMS:
            caught = any(
                act != model(*c, op_arg, defect=defect)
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
