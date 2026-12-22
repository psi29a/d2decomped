#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_0047da90: Escape-menu Right-key handler (choice wraps, slider clamps).

    cd tools/emu && .venv/bin/python menu_key_right.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 0047da90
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
FUNC = 0x0047DA90
PLAY_SOUND = 0x004B9A00
MSG_DISPATCH = 0x00420290
SEL_IDX = 0x007BC938
ROWS_PTR = 0x007BC940
ROW_STRIDE = 0x550
CALL_LIMIT = 50000

CLAIMS = (
    "choice_clamps_instead_of_wrap",
    "slider_wraps_instead_of_clamp",
    "ignore_disabled",
    "skip_select_cb",
    "sound_when_unchanged",
    "wrong_msg_flags",
)


class CaseFailure(Exception):
    pass


def simulate(case, row_addr, msg_ptr, claim=None):
    idx, rtype, pred, has_sel, limit_n, val = case
    new_val = val
    enabled = (pred is None) or (pred != 0)
    if enabled or claim == "ignore_disabled":
        max_v = (limit_n - 1) & 0xFFFFFFFF
        if rtype == 1:
            cand = (val + 1) & 0xFFFFFFFF
            if cand > max_v:
                cand = max_v if claim == "choice_clamps_instead_of_wrap" else 0
            new_val = cand
        elif rtype == 2:
            cand = (val + 1) & 0xFFFFFFFF
            if cand > max_v:
                cand = 0 if claim == "slider_wraps_instead_of_clamp" else max_v
            new_val = cand
    changed = new_val != val
    sel_calls = []
    sounds = []
    if changed:
        if has_sel and claim != "skip_select_cb":
            sel_calls.append((row_addr, 0))
        sounds.append((1, 0, 0, 0, 0))
    elif claim == "sound_when_unchanged":
        sounds.append((1, 0, 0, 0, 0))
    flags = (0, 1) if claim == "wrong_msg_flags" else (1, 0)
    return new_val, sel_calls, sounds, flags, msg_ptr


def fixed_cases():
    return [
        (0, 1, None, True, 4, 3),
        (1, 2, 1, True, 5, 4),
        (2, 1, 0, True, 4, 1),
        (0, 2, None, True, 5, 2),
        (1, 0, None, True, 4, 1),
        (2, 1, 1, False, 3, 1),
    ]


def build_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    while len(cases) < count:
        limit_n = rng.randrange(1, 8)
        cases.append((
            rng.randrange(0, 4),
            rng.choice((-1, 0, 1, 2, 3)),
            rng.choice((None, 0, 1)),
            rng.choice((False, True)),
            limit_n,
            rng.randrange(0, limit_n),
        ))
    return cases


def verify(machine, state, ptrs, case, claim=None):
    rows_base, msg_ptr, cb_true, cb_false, cb_sel = ptrs
    idx, rtype, pred, has_sel, limit_n, val = case
    mu = machine.mu
    machine.w32(SEL_IDX, idx)
    machine.w32(ROWS_PTR, rows_base)
    row_addr = rows_base + idx * ROW_STRIDE
    machine.w32(row_addr, rtype & 0xFFFFFFFF)
    machine.w32(row_addr + 0x110, 0 if pred is None else (cb_true if pred else cb_false))
    machine.w32(row_addr + 0x114, cb_sel if has_sel else 0)
    machine.w32(row_addr + 0x120, limit_n)
    machine.w32(row_addr + 0x124, val)
    machine.w32(msg_ptr + 0x18, 0xDEAD)
    machine.w32(msg_ptr + 0x1C, 0xBEEF)
    state["sel"].clear()
    state["sounds"].clear()
    state["dispatches"].clear()

    saved = {r: mu.reg_read(r) for r in (UC_X86_REG_EBX, UC_X86_REG_ESI, UC_X86_REG_EDI, UC_X86_REG_EBP)}
    esp0 = emu.STACK + emu.STACK_SIZE - 0x1000

    machine.call(FUNC, msg_ptr, limit=CALL_LIMIT)

    want_val, want_sel, want_snd, want_flags, want_msg = simulate(case, row_addr, msg_ptr, claim)
    diffs = []
    if machine.r32(row_addr + 0x124) != want_val:
        diffs.append(f"val={machine.r32(row_addr + 0x124)} want {want_val}")
    if state["sel"] != want_sel:
        diffs.append(f"sel={state['sel']} want {want_sel}")
    if state["sounds"] != want_snd:
        diffs.append(f"sounds={state['sounds']} want {want_snd}")
    got_flags = (machine.r32(msg_ptr + 0x18), machine.r32(msg_ptr + 0x1C))
    if got_flags != want_flags:
        diffs.append(f"flags={got_flags} want {want_flags}")
    if state["dispatches"] != [want_msg]:
        diffs.append(f"dispatches={state['dispatches']} want {[want_msg]}")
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
    ap = argparse.ArgumentParser(description="Oracle for FUN_0047da90 (menu_key_right)")
    ap.add_argument("--exe", required=True, help="path to stock 1.14d Game.exe")
    ap.add_argument("--count", type=int, default=40, help="minimum total cases to run")
    ap.add_argument("--seed", type=int, default=20261222, help="PRNG seed")
    ap.add_argument("--mutation-check", action="store_true", help="verify planted model bugs fail")
    args = ap.parse_args()

    digest = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    if digest != GAME_SHA256:
        raise SystemExit(f"unexpected exe sha256: {digest}")

    machine = emu.Emu(args.exe)
    rows_base = machine.alloc(ROW_STRIDE * 4)
    msg_ptr = machine.alloc(0x40)
    cb_true = machine.alloc(0x10)
    cb_false = machine.alloc(0x10)
    cb_sel = machine.alloc(0x10)
    state = {"sel": [], "sounds": [], "dispatches": []}

    def on_sound(e):
        state["sounds"].append((
            e.mu.reg_read(UC_X86_REG_ECX),
            e.mu.reg_read(UC_X86_REG_EDX),
            e.arg(0), e.arg(1), e.arg(2),
        ))
        return 0

    def on_dispatch(e):
        state["dispatches"].append(e.arg(0))
        return 0

    def on_sel(e):
        state["sel"].append((e.mu.reg_read(UC_X86_REG_ECX), e.mu.reg_read(UC_X86_REG_EDX)))
        return 0

    machine.hook(PLAY_SOUND, on_sound, 3)
    machine.hook(MSG_DISPATCH, on_dispatch, 1)
    machine.hook(cb_true, lambda e: 1, 0)
    machine.hook(cb_false, lambda e: 0, 0)
    machine.hook(cb_sel, on_sel, 0)
    cases = build_cases(args.count, args.seed)
    ptrs = (rows_base, msg_ptr, cb_true, cb_false, cb_sel)
    run_suite(machine, state, ptrs, cases)
    print(f"FUN_0047da90 (menu_key_right): {len(cases)} cases ok")

    if args.mutation_check:
        escaped = []
        for claim in CLAIMS:
            try:
                run_suite(machine, state, ptrs, cases, claim=claim)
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
