#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_004f0710: cltdo 75 Siege Beast Stomp.

    cd tools/emu && .venv/bin/python cltdo_75_siege_beast_stomp.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 004f0710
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
FUNC = 0x004F0710
TABLES_PTR = 0x00744304
SHAKE_FN = 0x00476A80
CALL_LIMIT = 50000
SKILL_COUNT = 5

CLAIMS = (
    "wrong_return_zero",
    "skip_ms_scale",
    "wrong_p1_offset",
    "wrong_p2_offset",
    "wrong_p3_offset",
    "wrong_p4_offset",
)


class CaseFailure(Exception):
    pass


def trunc_div25(v):
    return int((v * 1000) / 25) & 0xFFFFFFFF


def simulate(case, rows, claim=None):
    skill_id = case
    if 0 <= skill_id < SKILL_COUNT:
        p1, p2, p3, p4 = rows[skill_id]
    else:
        p1, p2, p3, p4 = 0, 0, 0, 0
    if claim == "wrong_p1_offset":
        p1 = p2
    elif claim == "wrong_p2_offset":
        p2 = p3
    elif claim == "wrong_p3_offset":
        p3 = p4
    elif claim == "wrong_p4_offset":
        p4 = p1
    if claim == "skip_ms_scale":
        a2, a3, a4 = p2 & 0xFFFFFFFF, p3 & 0xFFFFFFFF, p4 & 0xFFFFFFFF
    else:
        a2, a3, a4 = trunc_div25(p2), trunc_div25(p3), trunc_div25(p4)
    ret = 0 if claim == "wrong_return_zero" else 1
    return ret, [("shake", p1 & 0xFFFFFFFF, a2, a3, a4)]


def fixed_cases():
    return [0, 1, 2, -1, SKILL_COUNT, 3]


def build_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    while len(cases) < count:
        cases.append(rng.randint(-2, SKILL_COUNT + 2))
    return cases


def verify(machine, state, rows, case, claim=None):
    skill_id = case
    mu = machine.mu
    state["events"].clear()

    saved = {r: mu.reg_read(r) for r in (UC_X86_REG_EBX, UC_X86_REG_ESI, UC_X86_REG_EDI, UC_X86_REG_EBP)}
    esp0 = emu.STACK + emu.STACK_SIZE - 0x1000

    ret = machine.call(FUNC, 0, ecx=0, edx=skill_id & 0xFFFFFFFF, limit=CALL_LIMIT)

    want_ret, want_events = simulate(case, rows, claim)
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


def run_suite(machine, state, rows, cases, claim=None):
    for case in cases:
        verify(machine, state, rows, case, claim)


def main():
    ap = argparse.ArgumentParser(description="Oracle for FUN_004f0710 (cltdo_75_siege_beast_stomp)")
    ap.add_argument("--exe", required=True, help="path to stock 1.14d Game.exe")
    ap.add_argument("--count", type=int, default=40, help="minimum total cases to run")
    ap.add_argument("--seed", type=int, default=20261222, help="PRNG seed")
    ap.add_argument("--mutation-check", action="store_true", help="verify planted model bugs fail")
    args = ap.parse_args()

    digest = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    if digest != GAME_SHA256:
        raise SystemExit(f"unexpected exe sha256: {digest}")

    machine = emu.Emu(args.exe)
    mu = machine.mu
    tables = machine.alloc(0xC00)
    skills = machine.alloc(SKILL_COUNT * 0x23C)
    rows = [
        (5, 10, 20, 30),
        (12, -7, 15, 25),
        (0, 3, 0, 9),
        (100, 1, 2, 3),
        (42, 8, 16, 24),
    ]
    for i, (p1, p2, p3, p4) in enumerate(rows):
        mu.mem_write(skills + i * 0x23C + 0x148, struct.pack("<iiii", p1, p2, p3, p4))

    mu.mem_write(TABLES_PTR, struct.pack("<I", tables))
    mu.mem_write(tables + 0xB98, struct.pack("<I", skills))
    mu.mem_write(tables + 0xBA0, struct.pack("<I", SKILL_COUNT))

    state = {"events": []}

    def on_shake(e):
        state["events"].append((
            "shake",
            e.mu.reg_read(UC_X86_REG_ECX),
            e.mu.reg_read(UC_X86_REG_EDX),
            e.arg(0),
            e.arg(1),
        ))
        return 0

    machine.hook(SHAKE_FN, on_shake, 2)
    cases = build_cases(args.count, args.seed)
    run_suite(machine, state, rows, cases)
    print(f"FUN_004f0710 (cltdo_75_siege_beast_stomp): {len(cases)} cases ok")

    if args.mutation_check:
        escaped = []
        for claim in CLAIMS:
            try:
                run_suite(machine, state, rows, cases, claim=claim)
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
