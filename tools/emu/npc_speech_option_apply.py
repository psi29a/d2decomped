#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_0047cef0: Apply NPC speech option mode (audio/text/both).

    cd tools/emu && .venv/bin/python npc_speech_option_apply.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 0047cef0
"""

import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x0047CEF0
NPC_SPEECH_SET = 0x00514D60
SET_72AE24 = 0x004E0690
TAIL_49D570 = 0x0049D570
CALL_LIMIT = 20000

CLAIMS = (
    "skip_npc_speech_set",
    "case0_wrong_pair",
    "case1_wrong_pair",
    "case2_wrong_pair",
    "default_calls_tail",
    "wrong_default_eax",
)


def model(val, tail_ret, defect=None):
    events = []
    if defect != "skip_npc_speech_set":
        events.append(("speech_set", val))
    if val == 0:
        pair = (0, 1) if defect == "case0_wrong_pair" else (1, 0)
        events.append(("set_72ae24", pair[0]))
        events.append(("tail", pair[1]))
        return (tail_ret, tuple(events))
    if val == 1:
        pair = (1, 0) if defect == "case1_wrong_pair" else (0, 1)
        events.append(("set_72ae24", pair[0]))
        events.append(("tail", pair[1]))
        return (tail_ret, tuple(events))
    if val == 2:
        pair = (0, 0) if defect == "case2_wrong_pair" else (1, 1)
        events.append(("set_72ae24", pair[0]))
        events.append(("tail", pair[1]))
        return (tail_ret, tuple(events))
    if defect == "default_calls_tail":
        events.append(("tail", 0))
        return (tail_ret, tuple(events))
    ret = (val - 1) & 0xFFFFFFFF if defect == "wrong_default_eax" else (val - 2) & 0xFFFFFFFF
    return (ret, tuple(events))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x47CEF0)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    ctrl = machine.alloc(0x200)
    state = {"events": [], "tail_ret": 0}

    def on_speech_set(e):
        v = e.mu.reg_read(UC_X86_REG_ECX)
        state["events"].append(("speech_set", v))
        return v

    def on_set_72ae24(e):
        state["events"].append(("set_72ae24", e.mu.reg_read(UC_X86_REG_ECX)))
        return 0

    def on_tail(e):
        state["events"].append(("tail", e.mu.reg_read(UC_X86_REG_ECX)))
        return state["tail_ret"]

    machine.hook(NPC_SPEECH_SET, on_speech_set, 0)
    machine.hook(SET_72AE24, on_set_72ae24, 0)
    machine.hook(TAIL_49D570, on_tail, 0)

    rng = random.Random(args.seed)
    cases = [
        (0, 0x1111),
        (1, 0x2222),
        (2, 0x3333),
        (3, 0x4444),
        (0xFFFFFFFF, 0x5555),
    ]
    for _ in range(args.count):
        v = rng.choice((0, 1, 2, 3, 4, rng.getrandbits(32)))
        cases.append((v, rng.getrandbits(32)))

    actuals = []
    for val, tret in cases:
        machine.w32(ctrl + 0x124, val)
        state["events"].clear()
        state["tail_ret"] = tret
        eax = machine.call(FUNC, ecx=ctrl, limit=CALL_LIMIT)
        actuals.append((eax & 0xFFFFFFFF, tuple(state["events"])))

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
