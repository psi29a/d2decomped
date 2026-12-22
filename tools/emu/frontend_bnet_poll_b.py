#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_0043b940: Frontend Battle.net poll callback B (vtable +0xa0/+0x68/+0x10).

    cd tools/emu && .venv/bin/python frontend_bnet_poll_b.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 0043b940
"""

import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import (
    UC_X86_REG_EBP,
    UC_X86_REG_EBX,
    UC_X86_REG_EDI,
    UC_X86_REG_EIP,
    UC_X86_REG_ESI,
    UC_X86_REG_ESP,
)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x0043B940
FLUSH_FN = 0x004F9190
READ_FLAG = 0x0042F6D0
VTBL_PTR = 0x0077ABF0
GATE_FLAG = 0x0077AC04
CALL_LIMIT = 50000

CLAIMS = (
    "skip_first_4f9190",
    "invert_flag_77ac04",
    "invert_slot_68",
    "invert_42f6d0",
    "skip_slot_10",
    "return_zero",
)


class CaseFailure(Exception):
    pass


def simulate(case, claim=None):
    reta0, flag, ret68, ret_rd = case
    events = ["slota0"]
    if reta0 != 0 and claim != "skip_first_4f9190":
        events.append("flush")
    flag_zero = (flag != 0) if claim == "invert_flag_77ac04" else (flag == 0)
    run_10 = True
    if flag_zero:
        events.append("slot68")
        s68_nz = (ret68 == 0) if claim == "invert_slot_68" else (ret68 != 0)
        if s68_nz:
            events.append("read_flag")
            rd_zero = (ret_rd != 0) if claim == "invert_42f6d0" else (ret_rd == 0)
            if rd_zero:
                run_10 = False
    if run_10:
        if claim != "skip_slot_10":
            events.append("slot10")
        events.append("flush")
    ret = 0 if claim == "return_zero" else 1
    return ret, events


def fixed_cases():
    return [
        (0, 0, 1, 0),
        (1, 0, 1, 0),
        (0, 1, 1, 0),
        (0, 0, 0, 0),
        (0, 0, 1, 1),
        (1, 1, 0, 1),
    ]


def build_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    while len(cases) < count:
        cases.append((
            rng.choice((0, 1, 5)),
            rng.choice((0, 1, 2)),
            rng.choice((0, 1, 3)),
            rng.choice((0, 1, 4)),
        ))
    return cases


def verify(machine, state, vtbl, case, claim=None):
    reta0, flag, ret68, ret_rd = case
    mu = machine.mu
    machine.w32(VTBL_PTR, vtbl)
    machine.w32(GATE_FLAG, flag)
    state["events"].clear()
    state["reta0"] = reta0
    state["ret68"] = ret68
    state["ret_rd"] = ret_rd

    saved = {r: mu.reg_read(r) for r in (UC_X86_REG_EBX, UC_X86_REG_ESI, UC_X86_REG_EDI, UC_X86_REG_EBP)}
    esp0 = emu.STACK + emu.STACK_SIZE - 0x1000

    got_ret = machine.call(FUNC, 0x1234, limit=CALL_LIMIT)

    want_ret, want_events = simulate(case, claim)
    diffs = []
    if got_ret != want_ret:
        diffs.append(f"ret={got_ret} want {want_ret}")
    if state["events"] != want_events:
        diffs.append(f"events={state['events']} want {want_events}")
    for r, v in saved.items():
        if mu.reg_read(r) != v:
            diffs.append(f"clobbered reg {r}")
    if mu.reg_read(UC_X86_REG_ESP) != esp0:
        diffs.append(f"ESP={mu.reg_read(UC_X86_REG_ESP):#x} want {esp0:#x}")
    if mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        diffs.append(f"EIP={mu.reg_read(UC_X86_REG_EIP):#x}")
    if diffs:
        raise CaseFailure("; ".join(diffs))


def run_suite(machine, state, vtbl, cases, claim=None):
    for case in cases:
        verify(machine, state, vtbl, case, claim)


def main():
    ap = argparse.ArgumentParser(description="Oracle for FUN_0043b940 (frontend_bnet_poll_b)")
    ap.add_argument("--exe", required=True, help="path to stock 1.14d Game.exe")
    ap.add_argument("--count", type=int, default=40, help="minimum total cases to run")
    ap.add_argument("--seed", type=int, default=20261222, help="PRNG seed")
    ap.add_argument("--mutation-check", action="store_true", help="verify planted model bugs fail")
    args = ap.parse_args()

    digest = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    if digest != GAME_SHA256:
        raise SystemExit(f"unexpected exe sha256: {digest}")

    machine = emu.Emu(args.exe)
    vtbl = machine.alloc(0xC0)
    cba0 = machine.alloc(0x10)
    cb68 = machine.alloc(0x10)
    cb10 = machine.alloc(0x10)
    machine.w32(vtbl + 0xA0, cba0)
    machine.w32(vtbl + 0x68, cb68)
    machine.w32(vtbl + 0x10, cb10)
    state = {"events": [], "reta0": 0, "ret68": 0, "ret_rd": 0}

    machine.hook(cba0, lambda e: (state["events"].append("slota0"), state["reta0"])[1], 0)
    machine.hook(cb68, lambda e: (state["events"].append("slot68"), state["ret68"])[1], 0)
    machine.hook(cb10, lambda e: (state["events"].append("slot10"), 0)[1], 0)
    machine.hook(FLUSH_FN, lambda e: (state["events"].append("flush"), 0)[1], 0)
    machine.hook(READ_FLAG, lambda e: (state["events"].append("read_flag"), state["ret_rd"])[1], 0)

    cases = build_cases(args.count, args.seed)
    run_suite(machine, state, vtbl, cases)
    print(f"FUN_0043b940 (frontend_bnet_poll_b): {len(cases)} cases ok")

    if args.mutation_check:
        escaped = []
        for claim in CLAIMS:
            try:
                run_suite(machine, state, vtbl, cases, claim=claim)
            except CaseFailure:
                print(f"  mutation {claim}: caught")
            else:
                print(f"  mutation {claim}: ESCAPED")
                escaped.append(claim)
        if escaped:
            raise SystemExit(f"escaped mutations: {', '.join(escaped)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
