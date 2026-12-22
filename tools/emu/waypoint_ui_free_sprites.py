#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_0049c650: Waypoint UI sprite teardown.

    cd tools/emu && .venv/bin/python waypoint_ui_free_sprites.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 0049c650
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
    UC_X86_REG_EIP,
    UC_X86_REG_ESI,
    UC_X86_REG_ESP,
)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x0049C650
FREE_SPRITE = 0x00478A00
GLOBALS = (0x007BF071, 0x007BF075, 0x007BF079)
CALL_LIMIT = 50000

CLAIMS = (
    "call_on_zero",
    "skip_first",
    "skip_second",
    "skip_third",
    "skip_zeroing",
    "reverse_order",
)


class CaseFailure(Exception):
    pass


def simulate(case, claim=None):
    vals = list(case)
    order = [2, 1, 0] if claim == "reverse_order" else [0, 1, 2]
    skip_idx = {"skip_first": 0, "skip_second": 1, "skip_third": 2}.get(claim, -1)
    events = []
    for i in order:
        if i == skip_idx:
            continue
        if vals[i] != 0 or claim == "call_on_zero":
            events.append(("free", vals[i]))
            if claim != "skip_zeroing":
                vals[i] = 0
    return tuple(vals), events


def fixed_cases():
    return [
        (0, 0, 0),
        (0x100010, 0x200020, 0x300030),
        (0x100010, 0, 0x300030),
        (0, 0x200020, 0),
        (0, 0, 0x300030),
    ]


def build_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    while len(cases) < count:
        cases.append(tuple(
            0 if rng.random() < 0.4 else rng.randrange(0x100000, 0x900000)
            for _ in range(3)
        ))
    return cases


def verify(machine, state, case, claim=None):
    mu = machine.mu
    for addr, val in zip(GLOBALS, case, strict=True):
        mu.mem_write(addr, struct.pack("<I", val))
    state["events"].clear()

    saved = {r: mu.reg_read(r) for r in (UC_X86_REG_EBX, UC_X86_REG_ESI, UC_X86_REG_EDI, UC_X86_REG_EBP)}
    esp0 = emu.STACK + emu.STACK_SIZE - 0x1000

    machine.call(FUNC, limit=CALL_LIMIT)

    got_vals = tuple(struct.unpack("<I", mu.mem_read(addr, 4))[0] for addr in GLOBALS)
    want_vals, want_events = simulate(case, claim)
    diffs = []
    if got_vals != want_vals:
        diffs.append(f"globals={got_vals} want {want_vals}")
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
    ap = argparse.ArgumentParser(description="Oracle for FUN_0049c650 (waypoint_ui_free_sprites)")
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

    def on_free(e):
        state["events"].append(("free", e.mu.reg_read(UC_X86_REG_ECX)))
        return 0

    machine.hook(FREE_SPRITE, on_free, 0)
    cases = build_cases(args.count, args.seed)
    run_suite(machine, state, cases)
    print(f"FUN_0049c650 (waypoint_ui_free_sprites): {len(cases)} cases ok")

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
