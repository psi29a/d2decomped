#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_0047d8a0: Escape-menu Down-key handler.

    cd tools/emu && .venv/bin/python menu_key_down.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 0047d8a0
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
FUNC = 0x0047D8A0
PLAY_SOUND = 0x004B9A00
MSG_DISPATCH = 0x00420290
SEL_IDX = 0x007BC938
COUNT_PTR = 0x007BC93C
ROWS_PTR = 0x007BC940
ROW_STRIDE = 0x550
CALL_LIMIT = 50000

CLAIMS = (
    "no_wrap_at_end",
    "dont_skip_title",
    "dont_skip_disabled",
    "wrong_sound_id",
    "wrong_msg_flags",
    "decrement_instead",
)


class CaseFailure(Exception):
    pass


def simulate(case, msg_ptr, claim=None):
    rows, start_idx = case
    n = len(rows)
    idx = start_idx
    step = -1 if claim == "decrement_instead" else 1
    for _ in range(n + 2):
        idx += step
        if idx >= n:
            idx = n - 1 if claim == "no_wrap_at_end" else 0
        elif idx < 0:
            idx = n - 1
        rtype, pred = rows[idx]
        if rtype == -1 and claim != "dont_skip_title":
            continue
        if pred == 0 and claim != "dont_skip_disabled":
            continue
        break
    snd = 2 if claim == "wrong_sound_id" else 1
    flags = (0, 1) if claim == "wrong_msg_flags" else (1, 0)
    return idx, (snd, 0, 0, 0, 0), flags, msg_ptr


def fixed_cases():
    return [
        ([(1, 1), (-1, None), (0, None)], 2),
        ([(0, None), (-1, None), (1, 0), (1, 1)], 0),
        ([(1, 1), (1, 0), (-1, None), (1, 1)], 0),
        ([(0, None), (0, None), (0, None)], 1),
    ]


def build_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    while len(cases) < count:
        n = rng.randrange(2, 7)
        rows = [(rng.choice((-1, 0, 1, 2)), rng.choice((None, 0, 1))) for _ in range(n)]
        good = rng.randrange(0, n)
        rows[good] = (rng.choice((0, 1, 2)), rng.choice((None, 1)))
        cases.append((rows, rng.randrange(0, n)))
    return cases


def verify(machine, state, ptrs, case, claim=None):
    rows_base, count_box, msg_ptr, cb_true, cb_false = ptrs
    rows, start_idx = case
    mu = machine.mu
    machine.w32(SEL_IDX, start_idx)
    machine.w32(count_box, len(rows))
    machine.w32(COUNT_PTR, count_box)
    machine.w32(ROWS_PTR, rows_base)
    for i, (rtype, pred) in enumerate(rows):
        base = rows_base + i * ROW_STRIDE
        machine.w32(base, rtype & 0xFFFFFFFF)
        cb = 0 if pred is None else (cb_true if pred else cb_false)
        machine.w32(base + 0x110, cb)
    machine.w32(msg_ptr + 0x18, 0xDEAD)
    machine.w32(msg_ptr + 0x1C, 0xBEEF)
    state["sounds"].clear()
    state["dispatches"].clear()

    saved = {r: mu.reg_read(r) for r in (UC_X86_REG_EBX, UC_X86_REG_ESI, UC_X86_REG_EDI, UC_X86_REG_EBP)}
    esp0 = emu.STACK + emu.STACK_SIZE - 0x1000

    machine.call(FUNC, msg_ptr, limit=CALL_LIMIT)

    want_idx, want_snd, want_flags, want_msg = simulate(case, msg_ptr, claim)
    diffs = []
    if machine.r32(SEL_IDX) != want_idx:
        diffs.append(f"idx={machine.r32(SEL_IDX)} want {want_idx}")
    if state["sounds"] != [want_snd]:
        diffs.append(f"sounds={state['sounds']} want {[want_snd]}")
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
    ap = argparse.ArgumentParser(description="Oracle for FUN_0047d8a0 (menu_key_down)")
    ap.add_argument("--exe", required=True, help="path to stock 1.14d Game.exe")
    ap.add_argument("--count", type=int, default=40, help="minimum total cases to run")
    ap.add_argument("--seed", type=int, default=20261222, help="PRNG seed")
    ap.add_argument("--mutation-check", action="store_true", help="verify planted model bugs fail")
    args = ap.parse_args()

    digest = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    if digest != GAME_SHA256:
        raise SystemExit(f"unexpected exe sha256: {digest}")

    machine = emu.Emu(args.exe)
    rows_base = machine.alloc(ROW_STRIDE * 8)
    count_box = machine.alloc(0x10)
    msg_ptr = machine.alloc(0x40)
    cb_true = machine.alloc(0x10)
    cb_false = machine.alloc(0x10)
    state = {"sounds": [], "dispatches": []}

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

    machine.hook(PLAY_SOUND, on_sound, 3)
    machine.hook(MSG_DISPATCH, on_dispatch, 1)
    machine.hook(cb_true, lambda e: 1, 0)
    machine.hook(cb_false, lambda e: 0, 0)
    cases = build_cases(args.count, args.seed)
    ptrs = (rows_base, count_box, msg_ptr, cb_true, cb_false)
    run_suite(machine, state, ptrs, cases)
    print(f"FUN_0047d8a0 (menu_key_down): {len(cases)} cases ok")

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
