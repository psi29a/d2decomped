#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_0054b380: C2S 0x22 packet handler.

    cd tools/emu && .venv/bin/python c2s_22_item_stack_stub.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 0054b380
"""

import argparse
import hashlib
import random
import struct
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
FUNC = 0x0054B380
CHECK_INV = 0x00549220
BODY_FN = 0x0055E9A0
CALL_LIMIT = 50000

CLAIMS = (
    "wrong_pkt_len",
    "wrong_len_err_code",
    "ignore_inv_err",
    "return_body_nonzero",
    "skip_outflag_check",
    "wrong_item_offset",
)


class CaseFailure(Exception):
    pass


def simulate(case, claim=None):
    game, player, pkt_len, item_id, inv_ret, body_ret, clear_flag = case
    req_len = 6 if claim == "wrong_pkt_len" else 5
    if pkt_len != req_len:
        return (2 if claim == "wrong_len_err_code" else 3), []
    iid = (item_id ^ 1) if claim == "wrong_item_offset" else item_id
    events = [("inv", game, player, iid)]
    if inv_ret != 0 and claim != "ignore_inv_err":
        return inv_ret, events
    events.append(("body", game, player, iid, 5))
    if body_ret != 0:
        return (body_ret if claim == "return_body_nonzero" else 0), events
    if clear_flag or claim == "skip_outflag_check":
        return 0, events
    return 3, events


def fixed_cases():
    # (game, player, pkt_len, item_id, inv_ret, body_ret, clear_flag)
    return [
        (0x400010, 0x500010, 4, 0x1111, 0, 0, False),
        (0x400010, 0x500010, 6, 0x2222, 0, 0, False),
        (0x400010, 0x500010, 5, 0x3333, 2, 0, False),
        (0x400010, 0x500010, 5, 0x4444, 0, 1, False),
        (0x400010, 0x500010, 5, 0x5555, 0, 0, True),
        (0x400010, 0x500010, 5, 0x6666, 0, 0, False),
    ]


def build_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    while len(cases) < count:
        cases.append((
            rng.randrange(0x100000, 0x900000),
            rng.randrange(0x100000, 0x900000),
            rng.choice((3, 5, 5, 5, 6)),
            rng.randrange(1, 0x7FFFFFFF),
            rng.choice((0, 0, 1, 2)),
            rng.choice((0, 0, 1, 2)),
            rng.choice((True, False)),
        ))
    return cases


def verify(machine, state, pkt_ptr, case, claim=None):
    game, player, pkt_len, item_id, inv_ret, body_ret, clear_flag = case
    mu = machine.mu
    mu.mem_write(pkt_ptr, struct.pack("<BI", 0x22, item_id))
    state["events"].clear()
    state["inv_ret"] = inv_ret
    state["body_ret"] = body_ret
    state["clear_flag"] = clear_flag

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
    ap = argparse.ArgumentParser(description="Oracle for FUN_0054b380 (c2s_22_item_stack_stub)")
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
    state = {"events": [], "inv_ret": 0, "body_ret": 0, "clear_flag": False}

    def on_inv(e):
        state["events"].append((
            "inv",
            e.mu.reg_read(UC_X86_REG_ECX),
            e.mu.reg_read(UC_X86_REG_EDX),
            e.arg(0),
        ))
        return state["inv_ret"]

    def on_body(e):
        flag_ptr = e.arg(1)
        init_flag = struct.unpack("<I", e.mu.mem_read(flag_ptr, 4))[0]
        state["events"].append((
            "body",
            e.mu.reg_read(UC_X86_REG_ECX),
            e.mu.reg_read(UC_X86_REG_EDX),
            e.arg(0),
            init_flag,
        ))
        if state["clear_flag"]:
            e.mu.mem_write(flag_ptr, struct.pack("<I", 0))
        return state["body_ret"]

    machine.hook(CHECK_INV, on_inv, 1)
    machine.hook(BODY_FN, on_body, 2)
    cases = build_cases(args.count, args.seed)
    run_suite(machine, state, pkt_ptr, cases)
    print(f"FUN_0054b380 (c2s_22_item_stack_stub): {len(cases)} cases ok")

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
