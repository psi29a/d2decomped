#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_0064fc20: Dynamic path origin reset.

    cd tools/emu && .venv/bin/python path_reset_origin.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 0064fc20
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
FUNC = 0x0064FC20
CALLEE = 0x0064C370
DEFAULT_A = 0x006EB7C8
DEFAULT_B = 0x006EB7CC
CALL_LIMIT = 50000

CLAIMS = (
    "skip_copy_second_pair",
    "skip_zero_28",
    "call_when_1c_zero",
    "skip_copy_20",
    "wrong_flag_bit",
    "wrong_callee_arg",
)


class CaseFailure(Exception):
    pass


def simulate(case, claim=None):
    def_a, def_b, init_fields = case
    f = dict(init_fields)
    f[0x00] = def_a
    f[0x04] = def_b
    if claim != "skip_copy_second_pair":
        f[0x08] = def_a
        f[0x0C] = def_b
    if claim != "skip_zero_28":
        f[0x28] = 0
    events = []
    if f[0x1C] != 0 or claim == "call_when_1c_zero":
        if claim != "skip_copy_20":
            f[0x20] = f[0x1C]
        arg = (f[0x30] ^ 1) if claim == "wrong_callee_arg" else f[0x30]
        events.append(("callee", arg))
        bit = 0x4 if claim == "wrong_flag_bit" else 0x2
        f[0x34] = (f[0x34] | bit) & 0xFFFFFFFF
    return f, events


def fixed_cases():
    return [
        (0x11223344, 0x55667788, {0x00: 1, 0x04: 2, 0x08: 3, 0x0C: 4, 0x1C: 0, 0x20: 9, 0x28: 7, 0x30: 0xAAA, 0x34: 0x10}),
        (0x11223344, 0x55667788, {0x00: 1, 0x04: 2, 0x08: 3, 0x0C: 4, 0x1C: 0x400100, 0x20: 9, 0x28: 7, 0x30: 0xBBB, 0x34: 0x10}),
        (0x0, 0x0, {0x00: 0xFF, 0x04: 0xFE, 0x08: 0xFD, 0x0C: 0xFC, 0x1C: 0x500200, 0x20: 0, 0x28: 12, 0x30: 0x1234, 0x34: 0x0}),
        (0xDEAD0001, 0xBEEF0002, {0x00: 0, 0x04: 0, 0x08: 0, 0x0C: 0, 0x1C: 0, 0x20: 0x77, 0x28: 99, 0x30: 0x88, 0x34: 0x2}),
    ]


def build_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    while len(cases) < count:
        f = {
            off: rng.randrange(0, 0x100000000)
            for off in (0x00, 0x04, 0x08, 0x0C, 0x1C, 0x20, 0x28, 0x30, 0x34)
        }
        if rng.random() < 0.4:
            f[0x1C] = 0
        cases.append((rng.randrange(0, 0x100000000), rng.randrange(0, 0x100000000), f))
    return cases


def verify(machine, state, path_ptr, case, claim=None):
    def_a, def_b, init_fields = case
    mu = machine.mu
    mu.mem_write(DEFAULT_A, struct.pack("<II", def_a, def_b))
    mu.mem_write(path_ptr, bytes(0x40))
    for off, val in init_fields.items():
        mu.mem_write(path_ptr + off, struct.pack("<I", val))
    state["events"].clear()

    saved = {r: mu.reg_read(r) for r in (UC_X86_REG_EBX, UC_X86_REG_ESI, UC_X86_REG_EDI, UC_X86_REG_EBP)}
    esp0 = emu.STACK + emu.STACK_SIZE - 0x1000

    machine.call(FUNC, path_ptr, limit=CALL_LIMIT)

    got_fields = {
        off: struct.unpack("<I", mu.mem_read(path_ptr + off, 4))[0]
        for off in init_fields
    }
    want_fields, want_events = simulate(case, claim)
    diffs = []
    if got_fields != want_fields:
        diffs.append(f"fields={got_fields} want {want_fields}")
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


def run_suite(machine, state, path_ptr, cases, claim=None):
    for case in cases:
        verify(machine, state, path_ptr, case, claim)


def main():
    ap = argparse.ArgumentParser(description="Oracle for FUN_0064fc20 (path_reset_origin)")
    ap.add_argument("--exe", required=True, help="path to stock 1.14d Game.exe")
    ap.add_argument("--count", type=int, default=40, help="minimum total cases to run")
    ap.add_argument("--seed", type=int, default=20261222, help="PRNG seed")
    ap.add_argument("--mutation-check", action="store_true", help="verify planted model bugs fail")
    args = ap.parse_args()

    digest = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    if digest != GAME_SHA256:
        raise SystemExit(f"unexpected exe sha256: {digest}")

    machine = emu.Emu(args.exe)
    path_ptr = machine.alloc(0x40)
    state = {"events": []}

    def on_callee(e):
        state["events"].append(("callee", e.arg(0)))
        return 0

    machine.hook(CALLEE, on_callee, 1)
    cases = build_cases(args.count, args.seed)
    run_suite(machine, state, path_ptr, cases)
    print(f"FUN_0064fc20 (path_reset_origin): {len(cases)} cases ok")

    if args.mutation_check:
        escaped = []
        for claim in CLAIMS:
            try:
                run_suite(machine, state, path_ptr, cases, claim=claim)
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
