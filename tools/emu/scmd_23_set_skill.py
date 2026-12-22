#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_0045de10: S2C 0x23 set-skill packet handler.

    cd tools/emu && .venv/bin/python scmd_23_set_skill.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 0045de10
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
FUNC = 0x0045DE10
FIND_UNIT = 0x00463990
SET_LEFT = 0x00643BC0
SET_RIGHT = 0x00643C50
CALL_LIMIT = 50000

CLAIMS = (
    "nonzero_unit_type",
    "call_on_null_unit",
    "swap_hands",
    "truncate_skill_byte",
    "wrong_item_id",
    "wrong_unit_id",
)


class CaseFailure(Exception):
    pass


def simulate(case, claim=None):
    unit_id, hand, skill, item_id, unit_ret = case
    uid = (unit_id + 1) & 0xFFFFFFFF if claim == "wrong_unit_id" else unit_id
    utype = 1 if claim == "nonzero_unit_type" else 0
    events = [("find", uid, utype)]
    if unit_ret == 0 and claim != "call_on_null_unit":
        return events
    sk = (skill & 0xFF) if claim == "truncate_skill_byte" else skill
    iid = (item_id ^ 1) if claim == "wrong_item_id" else item_id
    is_left = (hand == 0) if claim == "swap_hands" else (hand != 0)
    events.append(("left" if is_left else "right", unit_ret, sk, iid))
    return events


def fixed_cases():
    # (unit_id, hand, skill, item_id, unit_ret)
    return [
        (0x101, 0, 0x0123, 0xFFFFFFFF, 0x500010),
        (0x102, 1, 0x0245, 0x00000077, 0x500020),
        (0x103, 2, 0x0100, 0x12345678, 0x500030),
        (0x104, 1, 0x0015, 0xFFFFFFFF, 0),
    ]


def build_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    while len(cases) < count:
        cases.append((
            rng.randrange(1, 0x7FFF0000),
            rng.choice((0, 1, 2, 255)),
            rng.randrange(0, 0x10000),
            rng.choice((0xFFFFFFFF, rng.randrange(0, 0x7FFF0000))),
            rng.choice((0, rng.randrange(0x100000, 0x900000))),
        ))
    return cases


def verify(machine, state, pkt_ptr, case, claim=None):
    unit_id, hand, skill, item_id, unit_ret = case
    mu = machine.mu
    pkt = struct.pack("<BBIBHI", 0x23, 0, unit_id, hand, skill, item_id)
    mu.mem_write(pkt_ptr, pkt)
    state["events"].clear()
    state["unit_ret"] = unit_ret

    saved = {r: mu.reg_read(r) for r in (UC_X86_REG_EBX, UC_X86_REG_ESI, UC_X86_REG_EDI, UC_X86_REG_EBP)}
    esp0 = emu.STACK + emu.STACK_SIZE - 0x1000

    machine.call(FUNC, ecx=pkt_ptr, limit=CALL_LIMIT)

    want = simulate(case, claim)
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


def run_suite(machine, state, pkt_ptr, cases, claim=None):
    for case in cases:
        verify(machine, state, pkt_ptr, case, claim)


def main():
    ap = argparse.ArgumentParser(description="Oracle for FUN_0045de10 (scmd_23_set_skill)")
    ap.add_argument("--exe", required=True, help="path to stock 1.14d Game.exe")
    ap.add_argument("--count", type=int, default=40, help="minimum total cases to run")
    ap.add_argument("--seed", type=int, default=20261222, help="PRNG seed")
    ap.add_argument("--mutation-check", action="store_true", help="verify planted model bugs fail")
    args = ap.parse_args()

    digest = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    if digest != GAME_SHA256:
        raise SystemExit(f"unexpected exe sha256: {digest}")

    machine = emu.Emu(args.exe)
    pkt_ptr = machine.alloc(0x40)
    state = {"events": [], "unit_ret": 0}

    def on_find(e):
        state["events"].append(("find", e.mu.reg_read(UC_X86_REG_ECX), e.mu.reg_read(UC_X86_REG_EDX)))
        return state["unit_ret"]

    def on_left(e):
        state["events"].append(("left", e.arg(0), e.arg(1), e.arg(2)))
        return 0

    def on_right(e):
        state["events"].append(("right", e.arg(0), e.arg(1), e.arg(2)))
        return 0

    machine.hook(FIND_UNIT, on_find, 0)
    machine.hook(SET_LEFT, on_left, 3)
    machine.hook(SET_RIGHT, on_right, 3)
    cases = build_cases(args.count, args.seed)
    run_suite(machine, state, pkt_ptr, cases)
    print(f"FUN_0045de10 (scmd_23_set_skill): {len(cases)} cases ok")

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
