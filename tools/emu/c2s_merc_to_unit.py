#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_0054c4b0: C2S merc-to-unit packet handler.

    cd tools/emu && .venv/bin/python c2s_merc_to_unit.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 0054c4b0
"""

import argparse
import hashlib
import random
import struct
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
FUNC = 0x0054C4B0
WALK_CHECK = 0x00548F80
MERC_DISPATCH = 0x0054C430
CALL_LIMIT = 50000

CLAIMS = (
    "wrong_pkt_len",
    "allow_type_6",
    "wrong_type_err",
    "wrong_range_50",
    "ignore_walk_err",
    "wrong_action_code",
)


class CaseFailure(Exception):
    pass


def simulate(case, claim=None):
    game, player, pkt_len, merc_id, target_id, target_type, walk_ret, disp_ret = case
    req_len = 12 if claim == "wrong_pkt_len" else 13
    if pkt_len != req_len:
        return 3, []
    max_t = 7 if claim == "allow_type_6" else 6
    if (target_type & 0xFFFFFFFF) >= max_t:
        return (3 if claim == "wrong_type_err" else 2), []
    rng_val = 0x20 if claim == "wrong_range_50" else 0x32
    events = [("walk", game, target_type, target_id, player, rng_val)]
    if walk_ret != 0 and claim != "ignore_walk_err":
        return walk_ret, events
    act = 0x0D if claim == "wrong_action_code" else 0x0C
    events.append(("disp", merc_id, player, game, target_id, target_type, act))
    return disp_ret, events


def fixed_cases():
    # (game, player, pkt_len, merc_id, target_id, target_type, walk_ret, disp_ret)
    return [
        (0x400010, 0x500010, 12, 1, 2, 1, 0, 0),
        (0x400010, 0x500010, 13, 1, 2, 6, 0, 0),
        (0x400010, 0x500010, 13, 0xAA, 0xBB, 0, 0, 0),
        (0x400010, 0x500010, 13, 0xCC, 0xDD, 5, 0, 1),
        (0x400010, 0x500010, 13, 0xEE, 0xFF, 2, 2, 0),
        (0x400010, 0x500010, 13, 0x11, 0x22, 0xFFFFFFFF, 0, 0),
    ]


def build_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    while len(cases) < count:
        cases.append((
            rng.randrange(0x100000, 0x900000),
            rng.randrange(0x100000, 0x900000),
            rng.choice((12, 13, 13, 13, 14)),
            rng.randrange(1, 0x100000),
            rng.randrange(1, 0x100000),
            rng.choice((0, 1, 2, 3, 4, 5, 6, 7)),
            rng.choice((0, 0, 1, 2)),
            rng.choice((0, 1, 2)),
        ))
    return cases


def verify(machine, state, pkt_ptr, case, claim=None):
    game, player, pkt_len, merc_id, target_id, target_type, walk_ret, disp_ret = case
    mu = machine.mu
    mu.mem_write(pkt_ptr, struct.pack("<BIII", 0x62, merc_id, target_id, target_type))
    state["events"].clear()
    state["walk_ret"] = walk_ret
    state["disp_ret"] = disp_ret

    saved = {r: mu.reg_read(r) for r in (UC_X86_REG_EBX, UC_X86_REG_ESI, UC_X86_REG_EDI, UC_X86_REG_EBP)}
    esp0 = emu.STACK + emu.STACK_SIZE - 0x1000

    ret = machine.call(FUNC, pkt_ptr, pkt_len, ecx=game, edx=player, limit=CALL_LIMIT)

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


def run_suite(machine, state, pkt_ptr, cases, claim=None):
    for case in cases:
        verify(machine, state, pkt_ptr, case, claim)


def main():
    ap = argparse.ArgumentParser(description="Oracle for FUN_0054c4b0 (c2s_merc_to_unit)")
    ap.add_argument("--exe", required=True, help="path to stock 1.14d Game.exe")
    ap.add_argument("--count", type=int, default=40, help="minimum total cases to run")
    ap.add_argument("--seed", type=int, default=20261222, help="PRNG seed")
    ap.add_argument("--mutation-check", action="store_true", help="verify planted model bugs fail")
    args = ap.parse_args()

    digest = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    if digest != GAME_SHA256:
        raise SystemExit(f"unexpected exe sha256: {digest}")

    machine = emu.Emu(args.exe)
    pkt_ptr = machine.alloc(0x20)
    state = {"events": [], "walk_ret": 0, "disp_ret": 0}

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

    def on_disp(e):
        state["events"].append((
            "disp",
            e.mu.reg_read(UC_X86_REG_EAX),
            e.mu.reg_read(UC_X86_REG_EBX),
            e.mu.reg_read(UC_X86_REG_EDI),
            e.arg(0),
            e.arg(1),
            e.arg(2),
        ))
        return state["disp_ret"]

    machine.hook(WALK_CHECK, on_walk, 1)
    machine.hook(MERC_DISPATCH, on_disp, 3)
    cases = build_cases(args.count, args.seed)
    run_suite(machine, state, pkt_ptr, cases)
    print(f"FUN_0054c4b0 (c2s_merc_to_unit): {len(cases)} cases ok")

    if args.mutation_check:
        escaped = []
        for claim in CLAIMS:
            try:
                run_suite(machine, state, pkt_ptr, cases, claim=claim)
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
