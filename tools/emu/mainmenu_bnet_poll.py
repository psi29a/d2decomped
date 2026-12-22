#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_00431c90: Main-menu Battle.net poll.

    cd tools/emu && .venv/bin/python mainmenu_bnet_poll.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 00431c90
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
FUNC = 0x00431C90
POLL_FN = 0x0052A8B0
REFRESH_FN = 0x004F9190
G_90 = 0x00779990
G_74 = 0x00779974
CALL_LIMIT = 50000

CLAIMS = (
    "wrong_buf_size",
    "wrong_tag_af",
    "wrong_tag_b0",
    "skip_b0_zero",
    "skip_flag_74_check",
    "return_0_instead_of_1",
)


class CaseFailure(Exception):
    pass


def simulate(case, claim=None):
    poll_ret, tag, init90, init74 = case
    sz = 0x100 if claim == "wrong_buf_size" else 0x200
    events = [("poll", sz)]
    g90 = init90
    if poll_ret != 0xFFFFFFFF:
        af_tag = 0xAE if claim == "wrong_tag_af" else 0xAF
        b0_tag = 0xB1 if claim == "wrong_tag_b0" else 0xB0
        if tag == af_tag:
            g90 = 1
            events.append(("refresh",))
            return (0 if claim == "return_0_instead_of_1" else 1), g90, events
        if tag == b0_tag:
            if claim != "skip_b0_zero":
                g90 = 0
            if init74 != 0 and claim != "skip_flag_74_check":
                events.append(("refresh",))
            return (0 if claim == "return_0_instead_of_1" else 1), g90, events
    cond = (g90 != 0) or (init74 != 0 and claim != "skip_flag_74_check")
    if cond:
        events.append(("refresh",))
    return (0 if claim == "return_0_instead_of_1" else 1), g90, events


def fixed_cases():
    # (poll_ret, tag, init90, init74)
    return [
        (0xFFFFFFFF, 0x00, 0, 0),
        (0xFFFFFFFF, 0x00, 1, 0),
        (0xFFFFFFFF, 0x00, 0, 1),
        (1, 0xAF, 0, 0),
        (1, 0xB0, 1, 0),
        (1, 0xB0, 1, 1),
        (1, 0xB1, 0, 0),
    ]


def build_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    while len(cases) < count:
        cases.append((
            rng.choice((0xFFFFFFFF, 0, 1, 8)),
            rng.choice((0xAE, 0xAF, 0xB0, 0xB1, 0x00)),
            rng.choice((0, 1)),
            rng.choice((0, 1)),
        ))
    return cases


def verify(machine, state, case, claim=None):
    poll_ret, tag, init90, init74 = case
    mu = machine.mu
    mu.mem_write(G_90, struct.pack("<I", init90))
    mu.mem_write(G_74, struct.pack("<I", init74))
    state["events"].clear()
    state["poll_ret"] = poll_ret
    state["tag"] = tag

    saved = {r: mu.reg_read(r) for r in (UC_X86_REG_EBX, UC_X86_REG_ESI, UC_X86_REG_EDI, UC_X86_REG_EBP)}
    esp0 = emu.STACK + emu.STACK_SIZE - 0x1000

    ret = machine.call(FUNC, 0, limit=CALL_LIMIT)

    got90 = struct.unpack("<I", mu.mem_read(G_90, 4))[0]
    want_ret, want90, want_events = simulate(case, claim)
    diffs = []
    if ret != want_ret:
        diffs.append(f"ret={ret} want {want_ret}")
    if got90 != want90:
        diffs.append(f"g90={got90} want {want90}")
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
    ap = argparse.ArgumentParser(description="Oracle for FUN_00431c90 (mainmenu_bnet_poll)")
    ap.add_argument("--exe", required=True, help="path to stock 1.14d Game.exe")
    ap.add_argument("--count", type=int, default=40, help="minimum total cases to run")
    ap.add_argument("--seed", type=int, default=20261222, help="PRNG seed")
    ap.add_argument("--mutation-check", action="store_true", help="verify planted model bugs fail")
    args = ap.parse_args()

    digest = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    if digest != GAME_SHA256:
        raise SystemExit(f"unexpected exe sha256: {digest}")

    machine = emu.Emu(args.exe)
    state = {"events": [], "poll_ret": 0xFFFFFFFF, "tag": 0}

    def on_poll(e):
        buf = e.arg(0)
        sz = e.arg(1)
        state["events"].append(("poll", sz))
        e.mu.mem_write(buf, bytes([state["tag"] & 0xFF]))
        return state["poll_ret"]

    def on_refresh(_e):
        state["events"].append(("refresh",))
        return 0

    machine.hook(POLL_FN, on_poll, 2)
    machine.hook(REFRESH_FN, on_refresh, 0)
    cases = build_cases(args.count, args.seed)
    run_suite(machine, state, cases)
    print(f"FUN_00431c90 (mainmenu_bnet_poll): {len(cases)} cases ok")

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
