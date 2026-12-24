#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_004a43e0: Controls table selector.

    cd tools/emu && .venv/bin/python controls_table_select.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 004a43e0
"""

import argparse
import hashlib
import random
import struct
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
FUNC = 0x004A43E0
IS_EXPANSION = 0x0044DCC0
G_TABLE = 0x00724264
G_COUNT = 0x007C0274
G_STEP = 0x007C0278
G_SPAN = 0x007C027C
G_HEIGHT = 0x007A521C
CALL_LIMIT = 50000

CLAIMS = (
    "swap_expansion_branch",
    "wrong_table_ptr",
    "wrong_row_count",
    "wrong_scroll_span",
    "wrong_thumb_step",
    "skip_is_expansion_call",
)


class CaseFailure(Exception):
    pass


def simulate(case, claim=None):
    exp_ret, _height = case
    events = [] if claim == "skip_is_expansion_call" else [("is_expansion",)]
    is_exp = (exp_ret == 0) if claim == "swap_expansion_branch" else (exp_ret != 0)
    if is_exp:
        tbl, cnt, step, span = 0x00724468, 0x3E, 5, 0x2F
    else:
        tbl, cnt, step, span = 0x00724268, 0x33, 6, 0x24
    if claim == "wrong_table_ptr":
        tbl += 4
    elif claim == "wrong_row_count":
        cnt += 1
    elif claim == "wrong_scroll_span":
        span += 1
    elif claim == "wrong_thumb_step":
        step += 1
    return (tbl, cnt, step, span), events


def fixed_cases():
    return [
        (0, 600),
        (1, 600),
        (2, 480),
        (0, 480),
    ]


def build_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    while len(cases) < count:
        cases.append((
            rng.choice((0, 1, 2, 0xFF)),
            rng.choice((480, 600, 768, 1024)),
        ))
    return cases


def verify(machine, state, case, claim=None):
    exp_ret, height = case
    mu = machine.mu
    mu.mem_write(G_HEIGHT, struct.pack("<I", height))
    for addr in (G_TABLE, G_COUNT, G_STEP, G_SPAN):
        mu.mem_write(addr, struct.pack("<I", 0xCAFEBABE))
    state["events"].clear()
    state["ret"] = exp_ret

    saved = {r: mu.reg_read(r) for r in (UC_X86_REG_EBX, UC_X86_REG_ESI, UC_X86_REG_EDI, UC_X86_REG_EBP)}
    esp0 = emu.STACK + emu.STACK_SIZE - 0x1000

    machine.call(FUNC, limit=CALL_LIMIT)

    got = tuple(
        struct.unpack("<I", mu.mem_read(addr, 4))[0]
        for addr in (G_TABLE, G_COUNT, G_STEP, G_SPAN)
    )
    want, want_events = simulate(case, claim)
    diffs = []
    if got != want:
        diffs.append(f"got={got} want {want}")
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


def run_suite(machine, state, cases, claim=None):
    for case in cases:
        verify(machine, state, case, claim)


def main():
    ap = argparse.ArgumentParser(description="Oracle for FUN_004a43e0 (controls_table_select)")
    ap.add_argument("--exe", required=True, help="path to stock 1.14d Game.exe")
    ap.add_argument("--count", type=int, default=40, help="minimum total cases to run")
    ap.add_argument("--seed", type=int, default=20261222, help="PRNG seed")
    ap.add_argument("--mutation-check", action="store_true", help="verify planted model bugs fail")
    args = ap.parse_args()

    digest = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    if digest != GAME_SHA256:
        raise SystemExit(f"unexpected exe sha256: {digest}")

    machine = emu.Emu(args.exe)
    state = {"events": [], "ret": 0}

    def on_is_exp(_e):
        state["events"].append(("is_expansion",))
        return state["ret"]

    machine.hook(IS_EXPANSION, on_is_exp, 0)
    cases = build_cases(args.count, args.seed)
    run_suite(machine, state, cases)
    print(f"FUN_004a43e0 (controls_table_select): {len(cases)} cases ok")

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
