#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_00489f50: close stash UI silently (S->C 0x77 action 0x11) and free art pointers.

    cd tools/emu && .venv/bin/python stash_close_silent.py \
        --exe /path/to/game.exe --mutation-check

Disassembly (0x00489f50..0x00489faa, 91 bytes, 0-arg RET, 2 callees):
- If [0x7bcbf0] in (0xc, 0xd): zeroes [0x7bcbf0] and calls FUN_00455f20(ECX=0x19, EDX=1, 0).
- If [0x7bcc2c] != 0: calls FUN_00478a00(ECX=[0x7bcc2c]) and zeroes [0x7bcc2c].
- If [0x7bcc3c] != 0: calls FUN_00478a00(ECX=[0x7bcc3c]) and zeroes [0x7bcc3c].

# gaps-runs: 00489f50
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
FUNC = 0x00489F50
UI_SET = 0x00455F20
FREE_ART = 0x00478A00
G_STATE = 0x007BCBF0
G_ART1 = 0x007BCC2C
G_ART2 = 0x007BCC3C
CALL_LIMIT = 50000

CLAIMS = (
    "skip_state_0c",
    "skip_state_0d",
    "clear_other_state",
    "wrong_ui_panel",
    "skip_free_art1",
    "skip_free_art2",
)


class CaseFailure(Exception):
    pass


def simulate(case, claim=None):
    st, a1, a2 = case
    ui_calls = []
    out_st = st
    close_0c = (st == 0xC) and (claim != "skip_state_0c")
    close_0d = (st == 0xD) and (claim != "skip_state_0d")
    close_other = (st not in (0xC, 0xD)) and (claim == "clear_other_state")
    if close_0c or close_0d or close_other:
        out_st = 0
        panel = 0x18 if claim == "wrong_ui_panel" else 0x19
        ui_calls.append((panel, 1, 0))
    frees = []
    out_a1 = a1
    if a1 != 0 and claim != "skip_free_art1":
        frees.append(a1)
        out_a1 = 0
    out_a2 = a2
    if a2 != 0 and claim != "skip_free_art2":
        frees.append(a2)
        out_a2 = 0
    return ui_calls, frees, out_st, out_a1, out_a2


def fixed_cases():
    return [
        (0xC, 0x20010000, 0x20020000),
        (0xD, 0x20030000, 0),
        (0x5, 0, 0x20040000),
        (0x0, 0, 0),
    ]


def build_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    while len(cases) < count:
        st = rng.choice((0, 1, 5, 0xB, 0xC, 0xD, 0xE, 0x13))
        a1 = 0 if rng.random() < 0.4 else rng.randrange(0x1000, 0x7FFF0000)
        a2 = 0 if rng.random() < 0.4 else rng.randrange(0x1000, 0x7FFF0000)
        cases.append((st, a1, a2))
    return cases


def verify(machine, state, case, claim=None):
    st, a1, a2 = case
    mu = machine.mu
    machine.w32(G_STATE, st)
    machine.w32(G_ART1, a1)
    machine.w32(G_ART2, a2)
    state["ui"].clear()
    state["frees"].clear()

    saved = {r: mu.reg_read(r) for r in (UC_X86_REG_EBX, UC_X86_REG_ESI, UC_X86_REG_EDI, UC_X86_REG_EBP)}
    esp0 = emu.STACK + emu.STACK_SIZE - 0x1000

    machine.call(FUNC, limit=CALL_LIMIT)

    want_ui, want_f, want_st, want_a1, want_a2 = simulate(case, claim)
    diffs = []
    if state["ui"] != want_ui:
        diffs.append(f"ui={state['ui']} want {want_ui}")
    if state["frees"] != want_f:
        diffs.append(f"frees={state['frees']} want {want_f}")
    if machine.r32(G_STATE) != want_st:
        diffs.append(f"st={machine.r32(G_STATE):#x} want {want_st:#x}")
    if machine.r32(G_ART1) != want_a1:
        diffs.append(f"a1={machine.r32(G_ART1):#x} want {want_a1:#x}")
    if machine.r32(G_ART2) != want_a2:
        diffs.append(f"a2={machine.r32(G_ART2):#x} want {want_a2:#x}")
    for r, v in saved.items():
        if mu.reg_read(r) != v:
            diffs.append(f"clobbered reg {r}")
    if mu.reg_read(UC_X86_REG_ESP) != esp0:
        diffs.append(f"ESP={mu.reg_read(UC_X86_REG_ESP):#x} want {esp0:#x}")
    if mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        diffs.append(f"EIP={mu.reg_read(UC_X86_REG_EIP):#x}")
    if diffs:
        raise CaseFailure("; ".join(diffs))


def run_suite(machine, state, cases, claim=None):
    for case in cases:
        verify(machine, state, case, claim)


def main():
    ap = argparse.ArgumentParser(description="Oracle for FUN_00489f50 (stash_close_silent)")
    ap.add_argument("--exe", required=True, help="path to stock 1.14d Game.exe")
    ap.add_argument("--count", type=int, default=40, help="minimum total cases to run")
    ap.add_argument("--seed", type=int, default=20261222, help="PRNG seed")
    ap.add_argument("--mutation-check", action="store_true", help="verify planted model bugs fail")
    args = ap.parse_args()

    digest = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    if digest != GAME_SHA256:
        raise SystemExit(f"unexpected exe sha256: {digest}")

    machine = emu.Emu(args.exe)
    state = {"ui": [], "frees": []}

    def on_ui(e):
        state["ui"].append((e.mu.reg_read(UC_X86_REG_ECX), e.mu.reg_read(UC_X86_REG_EDX), e.arg(0)))
        return 0

    def on_free(e):
        state["frees"].append(e.mu.reg_read(UC_X86_REG_ECX))
        return 0

    machine.hook(UI_SET, on_ui, 1)
    machine.hook(FREE_ART, on_free, 0)
    cases = build_cases(args.count, args.seed)
    run_suite(machine, state, cases)
    print(f"FUN_00489f50 (stash_close_silent): {len(cases)} cases ok")

    if args.mutation_check:
        escaped = []
        for claim in CLAIMS:
            try:
                run_suite(machine, state, cases, claim=claim)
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
