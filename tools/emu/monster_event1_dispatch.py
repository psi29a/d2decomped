#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_005a7be0: Monster unit event 1 dispatcher (slot 1 of 0x6e2490).

    cd tools/emu && .venv/bin/python monster_event1_dispatch.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 005a7be0
"""

import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import (
    UC_X86_REG_EBP,
    UC_X86_REG_EBX,
    UC_X86_REG_ECX,
    UC_X86_REG_EDI,
    UC_X86_REG_EDX,
    UC_X86_REG_EIP,
    UC_X86_REG_ESI,
    UC_X86_REG_ESP,
)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x005A7BE0
LOOKUP_MODE = 0x005A78A0
SKILL_RESET = 0x005A7B30
CALL_LIMIT = 50000

CLAIMS = (
    "null_unit_nonzero_mode",
    "skip_reset_on_null_entry",
    "skip_reset_on_null_fn",
    "swap_callback_regs",
    "always_reset",
    "wrong_reset_arg",
)


class CaseFailure(Exception):
    pass


def simulate(case, unit_ptr, claim=None):
    game, has_unit, mode, has_entry, has_cb = case
    u_arg = unit_ptr if has_unit else 0
    m_arg = mode if has_unit else (1 if claim == "null_unit_nonzero_mode" else 0)
    events = [("lookup", u_arg, m_arg)]
    if not has_entry:
        if claim != "skip_reset_on_null_entry":
            events.append(("reset", u_arg if claim == "wrong_reset_arg" else game))
    elif not has_cb or claim == "always_reset":
        if claim != "skip_reset_on_null_fn" or claim == "always_reset":
            events.append(("reset", u_arg if claim == "wrong_reset_arg" else game))
    else:
        if claim == "swap_callback_regs":
            events.append(("cb", u_arg, game))
        else:
            events.append(("cb", game, u_arg))
    return events


def fixed_cases():
    return [
        (0x1001, False, 7, False, False),
        (0x1002, True, 3, False, False),
        (0x1003, True, 5, True, False),
        (0x1004, True, 9, True, True),
    ]


def build_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    while len(cases) < count:
        cases.append((
            rng.randrange(0x1000, 0x7FFF0000),
            rng.random() < 0.8,
            rng.randrange(0, 20),
            rng.random() < 0.7,
            rng.random() < 0.6,
        ))
    return cases


def verify(machine, state, ptrs, case, claim=None):
    unit_ptr, entry_ptr, cb_addr = ptrs
    game, has_unit, mode, has_entry, has_cb = case
    mu = machine.mu
    machine.view("unit", unit_ptr).mode = mode
    machine.view("monster_mode_entry", entry_ptr).callback = cb_addr if has_cb else 0
    state["events"].clear()
    state["entry_ret"] = entry_ptr if has_entry else 0

    saved = {r: mu.reg_read(r) for r in (UC_X86_REG_EBX, UC_X86_REG_ESI, UC_X86_REG_EDI, UC_X86_REG_EBP)}
    esp0 = emu.STACK + emu.STACK_SIZE - 0x1000

    machine.call(FUNC, 0xAAAA, 0xBBBB, ecx=game, edx=unit_ptr if has_unit else 0, limit=CALL_LIMIT)

    want = simulate(case, unit_ptr, claim)
    diffs = []
    if state["events"] != want:
        diffs.append(f"events={state['events']} want {want}")
    for r, v in saved.items():
        if mu.reg_read(r) != v:
            diffs.append(f"clobbered reg {r}")
    if mu.reg_read(UC_X86_REG_ESP) != esp0:
        diffs.append(f"ESP={mu.reg_read(UC_X86_REG_ESP):#x} want {esp0:#x}")
    if mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        diffs.append(f"EIP={mu.reg_read(UC_X86_REG_EIP):#x}")
    if diffs:
        raise CaseFailure("; ".join(diffs))


def run_suite(machine, state, ptrs, cases, claim=None):
    for case in cases:
        verify(machine, state, ptrs, case, claim)


def main():
    ap = argparse.ArgumentParser(description="Oracle for FUN_005a7be0 (monster_event1_dispatch)")
    ap.add_argument("--exe", required=True, help="path to stock 1.14d Game.exe")
    ap.add_argument("--count", type=int, default=40, help="minimum total cases to run")
    ap.add_argument("--seed", type=int, default=20261222, help="PRNG seed")
    ap.add_argument("--mutation-check", action="store_true", help="verify planted model bugs fail")
    args = ap.parse_args()

    digest = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    if digest != GAME_SHA256:
        raise SystemExit(f"unexpected exe sha256: {digest}")

    machine = emu.Emu(args.exe)
    unit_ptr = machine.alloc(0x40)
    entry_ptr = machine.alloc(0x20)
    cb_addr = machine.alloc(0x10)
    state = {"events": [], "entry_ret": 0}

    def on_lookup(e):
        state["events"].append(("lookup", e.mu.reg_read(UC_X86_REG_ECX), e.mu.reg_read(UC_X86_REG_EDX)))
        return state["entry_ret"]

    def on_reset(e):
        state["events"].append(("reset", e.arg(0)))
        return 0

    def on_cb(e):
        state["events"].append(("cb", e.mu.reg_read(UC_X86_REG_ECX), e.mu.reg_read(UC_X86_REG_EDX)))
        return 0

    machine.hook(LOOKUP_MODE, on_lookup, 0)
    machine.hook(SKILL_RESET, on_reset, 1)
    machine.hook(cb_addr, on_cb, 0)
    cases = build_cases(args.count, args.seed)
    run_suite(machine, state, (unit_ptr, entry_ptr, cb_addr), cases)
    print(f"FUN_005a7be0 (monster_event1_dispatch): {len(cases)} cases ok")

    if args.mutation_check:
        escaped = []
        for claim in CLAIMS:
            try:
                run_suite(machine, state, (unit_ptr, entry_ptr, cb_addr), cases, claim=claim)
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
