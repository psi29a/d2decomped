#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_0059b7d0: Act 2 Quest 4 object mode sync.

    cd tools/emu && .venv/bin/python a2q4_quest_obj_sync.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 0059b7d0
"""

import argparse
import hashlib
import random
import struct
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x0059B7D0
GET_QUEST = 0x00543640
SET_MODE = 0x00624690
FN_MODE2 = 0x00623830
CALL_LIMIT = 20000

CLAIMS = (
    "wrong_quest_id",
    "null_unit_zero_not_neg1",
    "skip_store_38",
    "call_mode2_on_1",
    "skip_mode2_call",
    "skip_set_mode",
)


def model(game, has_q, unit_ptr, unit_id, qmode16, init_38, defect=None):
    qid = 0xA if defect == "wrong_quest_id" else 0xB
    events = [("quest", game, qid)]
    if not has_q:
        return (init_38, tuple(events))
    if defect != "skip_set_mode":
        events.append(("set_mode", unit_ptr, qmode16 & 0xFFFF))
    if unit_ptr == 0:
        val = 0 if defect == "null_unit_zero_not_neg1" else 0xFFFFFFFF
    else:
        val = unit_id & 0xFFFFFFFF
    out_38 = init_38 if defect == "skip_store_38" else val
    want_m = 1 if defect == "call_mode2_on_1" else 2
    if (qmode16 & 0xFFFF) == want_m and defect != "skip_mode2_call":
        events.append(("mode2", unit_ptr))
    return (out_38, tuple(events))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x59B7D0)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    ctx = machine.alloc(0x20)
    qrec = machine.alloc(0x40)
    qdata = machine.alloc(0x60)
    unit_buf = machine.alloc(0x40)
    machine.w32(qrec + 0x18, qdata)
    state = {"events": [], "qret": 0}

    def on_quest(e):
        state["events"].append(("quest", e.mu.reg_read(UC_X86_REG_ECX), e.mu.reg_read(UC_X86_REG_EDX)))
        return state["qret"]

    def on_set_mode(e):
        state["events"].append(("set_mode", e.arg(0), e.arg(1)))
        return 0

    def on_mode2(e):
        state["events"].append(("mode2", e.arg(0)))
        return 0

    machine.hook(GET_QUEST, on_quest, 0)
    machine.hook(SET_MODE, on_set_mode, 2)
    machine.hook(FN_MODE2, on_mode2, 1)

    rng = random.Random(args.seed)
    cases = [
        (0x100, False, unit_buf, 0x42, 2, 0x77),
        (0x200, True, 0, 0x42, 2, 0x77),
        (0x300, True, unit_buf, 0x1234, 1, 0x77),
        (0x400, True, unit_buf, 0x5678, 2, 0x77),
        (0x500, True, unit_buf, 0x9ABC, 0, 0x77),
    ]
    for _ in range(args.count):
        has_q = rng.random() < 0.85
        uptr = unit_buf if rng.random() < 0.8 else 0
        cases.append((
            rng.getrandbits(32),
            has_q,
            uptr,
            rng.getrandbits(32),
            rng.choice((0, 1, 2, 3, rng.randint(0, 0xFFFF))),
            rng.getrandbits(32),
        ))

    actuals = []
    for game, has_q, uptr, uid, qm, i38 in cases:
        machine.w32(ctx, game)
        machine.w32(ctx + 4, uptr)
        machine.w32(unit_buf + 0x0C, uid)
        machine.w32(qdata + 0x38, i38)
        machine.mu.mem_write(qdata + 0x40, struct.pack("<H", qm & 0xFFFF))
        state["events"].clear()
        state["qret"] = qrec if has_q else 0
        machine.call(FUNC, ecx=ctx, limit=CALL_LIMIT)
        actuals.append((machine.r32(qdata + 0x38), tuple(state["events"])))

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
