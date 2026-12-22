#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_00549520: C2S object/item interaction validator.

    cd tools/emu && .venv/bin/python c2s_validate_object_item_op.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 00549520
"""

import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import (
    UC_X86_REG_EAX,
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
FUNC = 0x00549520
WALK_CHECK = 0x00548F80
CURSOR_CHECK = 0x005490E0
CALL_LIMIT = 50000

CLAIMS = (
    "wrong_unit_type",
    "wrong_range_50",
    "wrong_default_ret",
    "swap_op_2_3",
    "ignore_walk_error",
    "wrong_cursor_arg",
)


class CaseFailure(Exception):
    pass


def simulate(case, claim=None):
    game, player, obj_id, item_id, op_word, walk_ret, cursor_ret = case
    utype = 1 if claim == "wrong_unit_type" else 2
    rng_val = 0x20 if claim == "wrong_range_50" else 0x32
    events = [("walk", game, utype, obj_id, player, rng_val)]
    if walk_ret != 0 and claim != "ignore_walk_error":
        return walk_ret, events
    op = op_word & 0xFFFF
    if claim == "swap_op_2_3":
        op = 3 if op == 2 else (2 if op == 3 else op)
    if op == 2:
        return 0, events
    if op == 3:
        iid = (item_id ^ 1) if claim == "wrong_cursor_arg" else item_id
        events.append(("cursor", game, player, iid))
        return cursor_ret, events
    return (1 if claim == "wrong_default_ret" else 2), events


def fixed_cases():
    # (game, player, obj_id, item_id, op_word, walk_ret, cursor_ret)
    return [
        (0x400010, 0x500010, 0x11, 0x22, 2, 0, 0),
        (0x400010, 0x500010, 0x12, 0x33, 3, 0, 0),
        (0x400010, 0x500010, 0x13, 0x44, 3, 0, 1),
        (0x400010, 0x500010, 0x14, 0x55, 0xABCD0004, 0, 0),
        (0x400010, 0x500010, 0x15, 0x66, 2, 3, 0),
        (0x400010, 0x500010, 0x16, 0x77, 0xFFFF0002, 0, 0),
    ]


def build_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    while len(cases) < count:
        cases.append((
            rng.randrange(0x100000, 0x900000),
            rng.randrange(0x100000, 0x900000),
            rng.randrange(1, 0x10000),
            rng.randrange(1, 0x10000),
            (rng.randrange(0, 0x10000) << 16) | rng.choice((0, 1, 2, 3, 4, 9)),
            rng.choice((0, 0, 0, 1, 2, 3)),
            rng.choice((0, 1)),
        ))
    return cases


def verify(machine, state, case, claim=None):
    game, player, obj_id, item_id, op_word, walk_ret, cursor_ret = case
    mu = machine.mu
    state["events"].clear()
    state["walk_ret"] = walk_ret
    state["cursor_ret"] = cursor_ret

    mu.reg_write(UC_X86_REG_ESI, game)
    saved = {r: mu.reg_read(r) for r in (UC_X86_REG_EBX, UC_X86_REG_ESI, UC_X86_REG_EDI, UC_X86_REG_EBP)}
    esp0 = emu.STACK + emu.STACK_SIZE - 0x1000

    ret = machine.call(
        FUNC,
        item_id,
        op_word,
        regs={"eax": obj_id, "ecx": player, "esi": game},
        limit=CALL_LIMIT,
    )

    want_ret, want_events = simulate(case, claim)
    diffs = []
    if ret != want_ret:
        diffs.append(f"ret={ret} want {want_ret}")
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
    ap = argparse.ArgumentParser(description="Oracle for FUN_00549520 (c2s_validate_object_item_op)")
    ap.add_argument("--exe", required=True, help="path to stock 1.14d Game.exe")
    ap.add_argument("--count", type=int, default=40, help="minimum total cases to run")
    ap.add_argument("--seed", type=int, default=20261222, help="PRNG seed")
    ap.add_argument("--mutation-check", action="store_true", help="verify planted model bugs fail")
    args = ap.parse_args()

    digest = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    if digest != GAME_SHA256:
        raise SystemExit(f"unexpected exe sha256: {digest}")

    machine = emu.Emu(args.exe)
    state = {"events": [], "walk_ret": 0, "cursor_ret": 0}

    def on_walk(e):
        state["events"].append((
            "walk",
            e.mu.reg_read(UC_X86_REG_ECX),
            e.mu.reg_read(UC_X86_REG_EDX),
            e.mu.reg_read(UC_X86_REG_EAX),
            e.mu.reg_read(UC_X86_REG_EDI),
            e.arg(0),
        ))
        return state["walk_ret"]

    def on_cursor(e):
        state["events"].append((
            "cursor",
            e.mu.reg_read(UC_X86_REG_ECX),
            e.arg(0),
            e.arg(1),
        ))
        return state["cursor_ret"]

    machine.hook(WALK_CHECK, on_walk, 1)
    machine.hook(CURSOR_CHECK, on_cursor, 2)
    cases = build_cases(args.count, args.seed)
    run_suite(machine, state, cases)
    print(f"FUN_00549520 (c2s_validate_object_item_op): {len(cases)} cases ok")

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
