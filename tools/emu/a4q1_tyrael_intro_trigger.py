#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_005b36d0: Act 4 Q1 Tyrael intro trigger (word 0x18 bit 0 -> block 0).

    cd tools/emu && .venv/bin/python a4q1_tyrael_intro_trigger.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 005b36d0
"""

import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x005B36D0
PLAYER_DATA = 0x006221A0
QUEST_BIT_TEST = 0x0065C310
TRIGGER_BLOCK = 0x00543790
TYRAEL_CLASS = 0x16F
QUEST_WORD = 0x18
CALL_LIMIT = 20000

CLAIMS = (
    "wrong_npc_class",
    "wrong_quest_word",
    "invert_bit_check",
    "ignore_difficulty",
    "wrong_block_num",
    "wrong_cleared_npc_id",
)


def model(has_npc, npc_class, diff, qflags_arr, bit_ret, clear_npc_mid, quest_ptr, ev14, player_ptr, defect=None):
    target_cls = TYRAEL_CLASS + 1 if defect == "wrong_npc_class" else TYRAEL_CLASS
    if not has_npc or npc_class != target_cls:
        return ()
    events = [("pdata", player_ptr)]
    d = 0 if defect == "ignore_difficulty" else diff
    qw = QUEST_WORD + 1 if defect == "wrong_quest_word" else QUEST_WORD
    events.append(("bit_test", qflags_arr[d], qw, 0))
    fire = (bit_ret != 0) if defect == "invert_bit_check" else (bit_ret == 0)
    if fire:
        blk = 1 if defect == "wrong_block_num" else 0
        cid = (0 if defect == "wrong_cleared_npc_id" else 0xFFFFFFFF) if clear_npc_mid else npc_class
        events.append(("trigger", quest_ptr, ev14, cid, blk))
    return tuple(events)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x5B36D0)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    ev = machine.alloc(0x40)
    game = machine.alloc(0x100)
    npc = machine.alloc(0x40)
    pdata = machine.alloc(0x40)
    machine.w32(ev, game)

    state = {"events": [], "bit_ret": 0, "clear_mid": False}

    def on_pdata(e):
        state["events"].append(("pdata", e.arg(0)))
        return pdata

    def on_bit_test(e):
        state["events"].append(("bit_test", e.arg(0), e.arg(1), e.arg(2)))
        if state["clear_mid"]:
            e.w32(ev + 8, 0)
        return state["bit_ret"]

    def on_trigger(e):
        state["events"].append((
            "trigger",
            e.mu.reg_read(UC_X86_REG_ECX),
            e.mu.reg_read(UC_X86_REG_EDX),
            e.arg(0),
            e.arg(1),
        ))
        return 0

    machine.hook(PLAYER_DATA, on_pdata, 1)
    machine.hook(QUEST_BIT_TEST, on_bit_test, 3)
    machine.hook(TRIGGER_BLOCK, on_trigger, 2)

    rng = random.Random(args.seed)
    cases = [
        (False, TYRAEL_CLASS, 0, (0x10, 0x20, 0x30), 0, False, 0xAAA, 0xBBB, 0xCCC),
        (True, 0x100, 0, (0x10, 0x20, 0x30), 0, False, 0xAAA, 0xBBB, 0xCCC),
        (True, TYRAEL_CLASS, 1, (0x10, 0x20, 0x30), 1, False, 0xAAA, 0xBBB, 0xCCC),
        (True, TYRAEL_CLASS, 2, (0x10, 0x20, 0x30), 0, False, 0xAAA, 0xBBB, 0xCCC),
        (True, TYRAEL_CLASS, 1, (0x10, 0x20, 0x30), 0, True, 0xAAA, 0xBBB, 0xCCC),
    ]
    for _ in range(args.count):
        cases.append((
            rng.choice((False, True, True, True)),
            rng.choice((TYRAEL_CLASS, TYRAEL_CLASS, 0x16E, 0x170)),
            rng.choice((0, 1, 2)),
            (rng.getrandbits(32), rng.getrandbits(32), rng.getrandbits(32)),
            rng.choice((0, 0, 1)),
            rng.choice((False, False, True)),
            rng.getrandbits(32),
            rng.getrandbits(32),
            rng.getrandbits(32),
        ))

    actuals = []
    for c in cases:
        hnpc, ncls, diff, qfs, bret, cmid, qptr, ev14, pptr = c
        machine.w32(ev + 8, npc if hnpc else 0)
        machine.w32(ev + 0xC, pptr)
        machine.w32(ev + 0x14, ev14)
        machine.w32(npc + 4, ncls)
        machine.mu.mem_write(game + 0x6D, bytes([diff]))
        for i, qf in enumerate(qfs):
            machine.w32(pdata + 0x10 + i * 4, qf)
        state["events"].clear()
        state["bit_ret"] = bret
        state["clear_mid"] = cmid
        machine.call(FUNC, ecx=qptr, edx=ev, limit=CALL_LIMIT)
        actuals.append(tuple(state["events"]))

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
