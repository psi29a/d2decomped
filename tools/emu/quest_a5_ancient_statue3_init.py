#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_0058d150: Act 5 Q35 Ancient Statue 3 object init (slot 1 GUID at +0x18).

    cd tools/emu && .venv/bin/python quest_a5_ancient_statue3_init.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 0058d150
"""

import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_ECX, UC_X86_REG_EDX

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x0058D150
GET_QUEST = 0x00543640
SET_ANIM = 0x0058D0C0
QUEST_ID = 0x23
CALL_LIMIT = 5000

CLAIMS = (
    "wrong_quest_id",
    "wrong_null_guid",
    "wrong_unit_id_offset",
    "wrong_slot_offset",
    "wrong_tail_arg",
    "wrong_tail_edx_arg",
    "zero_return_value",
)


def model(game, has_unit, unit_id, unit_alt, tail_ret, defect=None):
    qid = QUEST_ID - 1 if defect == "wrong_quest_id" else QUEST_ID
    if not has_unit:
        guid = 0 if defect == "wrong_null_guid" else 0xFFFFFFFF
    else:
        guid = unit_alt if defect == "wrong_unit_id_offset" else unit_id
    slots = [0x11111111, 0x22222222, 0x33333333]
    idx = 0 if defect == "wrong_slot_offset" else 1
    slots[idx] = guid & 0xFFFFFFFF
    tail_ok = defect != "wrong_tail_arg"
    tail_edx_ok = defect != "wrong_tail_edx_arg"
    ret = 0 if defect == "zero_return_value" else (tail_ret & 0xFFFFFFFF)
    return (ret, tuple(slots), (("quest", game, qid), ("tail", tail_ok, tail_edx_ok)))


def fixed_cases():
    return [
        (0x9000, False, 0x1234, 0x5678, 0xAA),
        (0x9004, True, 0xABCD0001, 0xDEAD0002, 0xBB),
        (0x9008, True, 0, 0x11, 1),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    out = list(fixed_cases())
    for _ in range(count):
        out.append((
            rng.getrandbits(32),
            rng.choice((False, True, True)),
            rng.getrandbits(32),
            rng.getrandbits(32),
            rng.getrandbits(32),
        ))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x58D150)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    ctx = machine.alloc(0x20)
    unit = machine.alloc(0x20)
    qinfo = machine.alloc(0x20)
    qdata = machine.alloc(0x40)
    ctx_view = machine.view("init_ctx", ctx)
    unit_view = machine.view("unit", unit)
    quest_view = machine.view("quest_record", qinfo)
    qdata_view = machine.view("quest_data_act5", qdata)
    quest_view.data = qdata
    state = {"events": [], "tail_ret": 0}

    def on_quest(e):
        state["events"].append((
            "quest",
            e.mu.reg_read(UC_X86_REG_ECX),
            e.mu.reg_read(UC_X86_REG_EDX),
        ))
        return qinfo

    def on_tail(e):
        state["events"].append((
            "tail",
            e.mu.reg_read(UC_X86_REG_EAX) == ctx,
            e.mu.reg_read(UC_X86_REG_EDX) == qdata,
        ))
        return state["tail_ret"]

    machine.hook(GET_QUEST, on_quest, 0)
    machine.hook(SET_ANIM, on_tail, 0)

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for game, has_unit, unit_id, unit_alt, tail_ret in cases:
        state["events"].clear()
        state["tail_ret"] = tail_ret
        ctx_view.game = game
        ctx_view.obj = unit if has_unit else 0
        machine.w32(unit + 0x8, unit_alt)
        unit_view.id = unit_id
        qdata_view.statue_guid_0 = 0x11111111
        qdata_view.statue_guid_1 = 0x22222222
        qdata_view.statue_guid_2 = 0x33333333
        eax = machine.call(FUNC, ecx=ctx, limit=CALL_LIMIT)
        slots = (
            qdata_view.statue_guid_0,
            qdata_view.statue_guid_1,
            qdata_view.statue_guid_2,
        )
        actuals.append((eax & 0xFFFFFFFF, slots, tuple(state["events"])))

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
