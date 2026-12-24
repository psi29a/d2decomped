#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_0052c210: Enter client act during net-join state 2 transition.

    cd tools/emu && .venv/bin/python net_join_enter_act.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 0052c210
"""

import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x0052C210
FN_FMT_LINE = 0x00408090
FN_LOG_FATAL = 0x00408A60
FN_EXIT = 0x00681E09
FN_ACT_ENSURE = 0x0053AFB0
FN_ENTER_ACT = 0x0053ABE0
FN_SET_STATE = 0x005386D0
CALL_LIMIT = 20000

CLAIMS = (
    "wrong_fatal_line",
    "wrong_exit_code",
    "wrong_act_byte",
    "swap_game_client",
    "wrong_next_state",
    "skip_act_ensure",
)


def fixed_cases():
    return [
        (0x10001000, True, 0, 0x11),
        (0x10001000, False, 0, 0x22),
        (0x20002000, False, 4, 0x33),
        (0x30003000, False, 0xFF, 0x44),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    return [
        (
            rng.getrandbits(32),
            rng.random() < 0.2,
            rng.randint(0, 255),
            rng.getrandbits(32),
        )
        for _ in range(count)
    ]


def model(game, is_null, act, tail_ret, client_addr, defect=None):
    if is_null:
        line = 0x1C5 if defect == "wrong_fatal_line" else 0x1C4
        code = 0 if defect == "wrong_exit_code" else 0xFFFFFFFF
        events = (("fmt", line), ("fatal", 0x006CC837, 0x99990000), ("exit", code))
        return (True, None, events)
    events = []
    if defect != "skip_act_ensure":
        a = ((act + 1) & 0xFF) if defect == "wrong_act_byte" else (act & 0xFF)
        events.append(("act_ensure", game & 0xFFFFFFFF, a))
    if defect == "swap_game_client":
        events.append(("enter_act", client_addr, game & 0xFFFFFFFF))
    else:
        events.append(("enter_act", game & 0xFFFFFFFF, client_addr))
    st = 3 if defect == "wrong_next_state" else 2
    events.append(("set_state", client_addr, st))
    return (False, tail_ret & 0xFFFFFFFF, tuple(events))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x52C210)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    client_buf = machine.alloc(0x200)
    state = {"events": [], "exited": False, "tail_ret": 0}

    def on_fmt(e):
        state["events"].append(("fmt", e.arg(0)))
        return 0x99990000

    def on_fatal(e):
        state["events"].append(("fatal", e.arg(0), e.arg(1)))
        return 0

    def on_exit(e):
        state["events"].append(("exit", e.arg(0)))
        state["exited"] = True
        e.mu.emu_stop()
        return 0

    def on_act_ensure(e):
        ecx = e.mu.reg_read(UC_X86_REG_ECX) & 0xFFFFFFFF
        dl = e.mu.reg_read(UC_X86_REG_EDX) & 0xFF
        state["events"].append(("act_ensure", ecx, dl))
        return 0

    def on_enter_act(e):
        ecx = e.mu.reg_read(UC_X86_REG_ECX) & 0xFFFFFFFF
        edx = e.mu.reg_read(UC_X86_REG_EDX) & 0xFFFFFFFF
        state["events"].append(("enter_act", ecx, edx))
        return 0

    def on_set_state(e):
        ecx = e.mu.reg_read(UC_X86_REG_ECX) & 0xFFFFFFFF
        edx = e.mu.reg_read(UC_X86_REG_EDX) & 0xFFFFFFFF
        state["events"].append(("set_state", ecx, edx))
        return state["tail_ret"]

    machine.hook(FN_FMT_LINE, on_fmt, 0)
    machine.hook(FN_LOG_FATAL, on_fatal, 0)
    machine.hook(FN_EXIT, on_exit, 0)
    machine.hook(FN_ACT_ENSURE, on_act_ensure, 0)
    machine.hook(FN_ENTER_ACT, on_enter_act, 0)
    machine.hook(FN_SET_STATE, on_set_state, 0)

    cases = fixed_cases() + gen_cases(args.count, args.seed)
    actuals = []
    for game, is_null, act, tail_ret in cases:
        state["events"].clear()
        state["exited"] = False
        state["tail_ret"] = tail_ret
        machine.mu.mem_write(client_buf + 0x1AC, bytes([act & 0xFF]))
        cptr = 0 if is_null else client_buf
        eax = machine.call(FUNC, ecx=game, edx=cptr, limit=CALL_LIMIT)
        ret = None if state["exited"] else (eax & 0xFFFFFFFF)
        actuals.append((state["exited"], ret, tuple(state["events"])))

    for idx, (c, act) in enumerate(zip(cases, actuals, strict=True)):
        exp = model(*c, client_buf)
        assert act == exp, f"case {idx} mismatch: actual={act} expected={exp}"

    if args.mutation_check:
        for defect in CLAIMS:
            caught = any(
                act != model(*c, client_buf, defect=defect)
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
