#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_00488e70: Activate focus on a UI widget when no modal/NPC menu blocks it.

    cd tools/emu && .venv/bin/python ui_widget_focus_activate.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 00488e70
"""

import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x00488E70
FN_CHECK_STATE = 0x00453A90
FN_NPC_OPEN = 0x004B34A0
FN_SET_STATE = 0x00455F20
FN_ACTIVATE = 0x00420290
CALL_LIMIT = 20000

CLAIMS = (
    "wrong_check_id",
    "ignore_npc_menu_open",
    "invert_flag_check",
    "wrong_flag_bit",
    "wrong_field_18_value",
    "omit_field_1c_zero",
)


def fixed_cases():
    return [
        (1, 0, 0x00000000, 9, 8),
        (0, 1, 0x00000000, 9, 8),
        (0, 0, 0x00000000, 9, 8),
        (0, 0, 0x40000000, 9, 8),
        (0, 0, 0x20000000, 0, 7),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    return [
        (
            rng.choice((0, 0, 1, 2)),
            rng.choice((0, 0, 1)),
            rng.choice((0, 0x40000000, 0x20000000, rng.getrandbits(32))),
            rng.getrandbits(32),
            rng.getrandbits(32),
        )
        for _ in range(count)
    ]


def model(widget, state_ret, npc_ret, flags, init18, init1c, defect=None):
    cid = 4 if defect == "wrong_check_id" else 5
    events = [("check", cid)]
    if state_ret != 0:
        return (init18 & 0xFFFFFFFF, init1c & 0xFFFFFFFF, tuple(events))
    events.append(("npc_open",))
    if npc_ret != 0 and defect != "ignore_npc_menu_open":
        return (init18 & 0xFFFFFFFF, init1c & 0xFFFFFFFF, tuple(events))
    mask = 0x20000000 if defect == "wrong_flag_bit" else 0x40000000
    cond = bool(flags & mask) if defect == "invert_flag_check" else not bool(flags & mask)
    if cond:
        events.append(("set_state", 5, 0, 0))
    f18 = 2 if defect == "wrong_field_18_value" else 1
    f1c = (init1c & 0xFFFFFFFF) if defect == "omit_field_1c_zero" else 0
    events.append(("activate", widget & 0xFFFFFFFF))
    return (f18, f1c, tuple(events))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x488E70)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    widget = machine.alloc(0x40)
    state = {"events": [], "state_ret": 0, "npc_ret": 0}

    def on_check(e):
        state["events"].append(("check", e.mu.reg_read(UC_X86_REG_ECX) & 0xFFFFFFFF))
        return state["state_ret"]

    def on_npc(e):
        state["events"].append(("npc_open",))
        return state["npc_ret"]

    def on_set_state(e):
        ecx = e.mu.reg_read(UC_X86_REG_ECX) & 0xFFFFFFFF
        edx = e.mu.reg_read(UC_X86_REG_EDX) & 0xFFFFFFFF
        state["events"].append(("set_state", ecx, edx, e.arg(0)))
        return 0

    def on_activate(e):
        state["events"].append(("activate", e.arg(0)))
        return 0

    machine.hook(FN_CHECK_STATE, on_check, 0)
    machine.hook(FN_NPC_OPEN, on_npc, 0)
    machine.hook(FN_SET_STATE, on_set_state, 1)
    machine.hook(FN_ACTIVATE, on_activate, 1)

    cases = fixed_cases() + gen_cases(args.count, args.seed)
    actuals = []
    for state_ret, npc_ret, flags, init18, init1c in cases:
        state["events"].clear()
        state["state_ret"] = state_ret
        state["npc_ret"] = npc_ret
        machine.w32(widget + 0x0C, flags)
        machine.w32(widget + 0x18, init18)
        machine.w32(widget + 0x1C, init1c)
        machine.call(FUNC, widget, limit=CALL_LIMIT)
        actuals.append((machine.r32(widget + 0x18), machine.r32(widget + 0x1C), tuple(state["events"])))

    for idx, (c, act) in enumerate(zip(cases, actuals, strict=True)):
        exp = model(widget, *c)
        assert act == exp, f"case {idx} mismatch: actual={act} expected={exp}"

    if args.mutation_check:
        for defect in CLAIMS:
            caught = any(
                act != model(widget, *c, defect=defect)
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
