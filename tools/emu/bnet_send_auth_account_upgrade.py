#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_005223a0: Battle.net SID_AUTH_ACCOUNTUPGRADE (0x57) sender.

    cd tools/emu && .venv/bin/python bnet_send_auth_account_upgrade.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 005223a0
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
FUNC = 0x005223A0
RETRY_CNT = 0x00882538
PREPARE_FN = 0x00528660
SEND_PKT_FN = 0x0051C5C0
CALL_LIMIT = 50000

CLAIMS = (
    "skip_retry_inc",
    "allow_retry_2",
    "wrong_packet_id",
    "wrong_this_ptr",
    "swap_buf_args",
    "return_0_on_send",
)


class CaseFailure(Exception):
    pass


def simulate(case, claim=None):
    is_retry, init_cnt = case
    cnt = init_cnt
    if is_retry != 0:
        if claim != "skip_retry_inc":
            cnt = (cnt + 1) & 0xFFFFFFFF
        limit = 2 if claim == "allow_retry_2" else 1
        if cnt > limit:
            return 0, cnt, []
    this_ptr = 0x00882740 if claim == "wrong_this_ptr" else 0x0088273C
    bufs = (
        (0x008826A0, 0x00882680, 0x00882640, 0x00882660)
        if claim == "swap_buf_args"
        else (0x00882680, 0x008826A0, 0x00882640, 0x00882660)
    )
    pkt_id = 0x58 if claim == "wrong_packet_id" else 0x57
    events = [
        ("prep", this_ptr, *bufs),
        ("send", pkt_id, 0, 0),
    ]
    ret = 0 if claim == "return_0_on_send" else 1
    return ret, cnt, events


def fixed_cases():
    return [
        (0, 0),
        (0, 5),
        (1, 0),
        (1, 1),
        (1, 0xFFFFFFFF),
    ]


def build_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    while len(cases) < count:
        cases.append((
            rng.choice((0, 1, 2)),
            rng.choice((0, 1, 2, 3, 10, 0xFFFFFFFF)),
        ))
    return cases


def verify(machine, state, case, claim=None):
    is_retry, init_cnt = case
    mu = machine.mu
    mu.mem_write(RETRY_CNT, struct.pack("<I", init_cnt))
    state["events"].clear()

    saved = {r: mu.reg_read(r) for r in (UC_X86_REG_EBX, UC_X86_REG_ESI, UC_X86_REG_EDI, UC_X86_REG_EBP)}
    esp0 = emu.STACK + emu.STACK_SIZE - 0x1000

    ret = machine.call(FUNC, ecx=is_retry, limit=CALL_LIMIT)

    got_cnt = struct.unpack("<I", mu.mem_read(RETRY_CNT, 4))[0]
    want_ret, want_cnt, want_events = simulate(case, claim)
    diffs = []
    if ret != want_ret:
        diffs.append(f"ret={ret} want {want_ret}")
    if got_cnt != want_cnt:
        diffs.append(f"cnt={got_cnt} want {want_cnt}")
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
    ap = argparse.ArgumentParser(description="Oracle for FUN_005223a0 (bnet_send_auth_account_upgrade)")
    ap.add_argument("--exe", required=True, help="path to stock 1.14d Game.exe")
    ap.add_argument("--count", type=int, default=40, help="minimum total cases to run")
    ap.add_argument("--seed", type=int, default=20261222, help="PRNG seed")
    ap.add_argument("--mutation-check", action="store_true", help="verify planted model bugs fail")
    args = ap.parse_args()

    digest = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    if digest != GAME_SHA256:
        raise SystemExit(f"unexpected exe sha256: {digest}")

    machine = emu.Emu(args.exe)
    state = {"events": []}

    def on_prep(e):
        state["events"].append((
            "prep",
            e.mu.reg_read(UC_X86_REG_ECX),
            e.arg(0),
            e.arg(1),
            e.arg(2),
            e.arg(3),
        ))
        return 0

    def on_send(e):
        state["events"].append((
            "send",
            e.mu.reg_read(UC_X86_REG_ECX) & 0xFF,
            e.mu.reg_read(UC_X86_REG_EDX),
            e.arg(0),
        ))
        return 0

    machine.hook(PREPARE_FN, on_prep, 4)
    machine.hook(SEND_PKT_FN, on_send, 1)
    cases = build_cases(args.count, args.seed)
    run_suite(machine, state, cases)
    print(f"FUN_005223a0 (bnet_send_auth_account_upgrade): {len(cases)} cases ok")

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
