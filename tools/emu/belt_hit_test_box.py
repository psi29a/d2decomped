#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_004987e0: Belt slot rectangle hit-test.

    cd tools/emu && .venv/bin/python belt_hit_test_box.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 004987e0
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
FUNC = 0x004987E0
BELT_COPY = 0x00660CB0
BELT_RECT = 0x00660D10
G_RES = 0x007A5218
G_BELT = 0x00722354
CALL_LIMIT = 50000

CLAIMS = (
    "strict_left_cmp",
    "strict_right_cmp",
    "strict_top_cmp",
    "strict_bottom_cmp",
    "return_0_on_miss",
    "stop_before_last",
)


class CaseFailure(Exception):
    pass


def simulate(case, claim=None):
    belt_id, res_mode, x, y, rects = case
    events = [("copy", belt_id, res_mode)]
    limit = max(0, len(rects) - 1) if claim == "stop_before_last" else len(rects)
    for i in range(limit):
        left, right, top, bottom = rects[i]
        events.append(("rect", belt_id, res_mode, i))
        ok_l = (x > left) if claim == "strict_left_cmp" else (x >= left)
        ok_r = (x < right) if claim == "strict_right_cmp" else (x <= right)
        ok_t = (y > top) if claim == "strict_top_cmp" else (y >= top)
        ok_b = (y < bottom) if claim == "strict_bottom_cmp" else (y <= bottom)
        if ok_l and ok_r and ok_t and ok_b:
            return i, events
    return (0 if claim == "return_0_on_miss" else 0xFFFFFFFF), events


def fixed_cases():
    rects = [(10, 30, 100, 120), (35, 55, 100, 120), (60, 80, 100, 120)]
    return [
        (2, 1, 10, 110, rects),
        (2, 1, 30, 110, rects),
        (2, 1, 40, 100, rects),
        (2, 1, 40, 120, rects),
        (2, 1, 70, 110, rects),
        (2, 1, 5, 110, rects),
        (2, 1, 20, 110, []),
        (1, 0, -5, -5, [(-10, 0, -10, 0)]),
    ]


def build_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    while len(cases) < count:
        n = rng.randint(0, 6)
        rects = []
        for i in range(n):
            x0 = i * 30
            y0 = 400
            rects.append((x0, x0 + 24, y0, y0 + 24))
        cases.append((
            rng.randint(0, 4),
            rng.choice((0, 1)),
            rng.randint(-10, 200),
            rng.randint(390, 435),
            rects,
        ))
    return cases


def verify(machine, state, case, claim=None):
    belt_id, res_mode, x, y, rects = case
    mu = machine.mu
    mu.mem_write(G_BELT, struct.pack("<I", belt_id))
    mu.mem_write(G_RES, struct.pack("<I", res_mode))
    state["events"].clear()
    state["rects"] = rects

    mu.reg_write(UC_X86_REG_EDI, x & 0xFFFFFFFF)
    saved = {r: mu.reg_read(r) for r in (UC_X86_REG_EBX, UC_X86_REG_ESI, UC_X86_REG_EDI, UC_X86_REG_EBP)}
    esp0 = emu.STACK + emu.STACK_SIZE - 0x1000

    ret = machine.call(FUNC, y & 0xFFFFFFFF, regs={"edi": x & 0xFFFFFFFF}, limit=CALL_LIMIT)

    want_ret, want_events = simulate(case, claim)
    diffs = []
    if ret != want_ret:
        diffs.append(f"ret={ret:#x} want {want_ret:#x}")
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
    ap = argparse.ArgumentParser(description="Oracle for FUN_004987e0 (belt_hit_test_box)")
    ap.add_argument("--exe", required=True, help="path to stock 1.14d Game.exe")
    ap.add_argument("--count", type=int, default=40, help="minimum total cases to run")
    ap.add_argument("--seed", type=int, default=20261222, help="PRNG seed")
    ap.add_argument("--mutation-check", action="store_true", help="verify planted model bugs fail")
    args = ap.parse_args()

    digest = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    if digest != GAME_SHA256:
        raise SystemExit(f"unexpected exe sha256: {digest}")

    machine = emu.Emu(args.exe)
    state = {"events": [], "rects": []}

    def on_copy(e):
        belt_id = e.arg(0)
        res_mode = e.arg(1)
        rec_ptr = e.arg(2)
        state["events"].append(("copy", belt_id, res_mode))
        e.mu.mem_write(rec_ptr, bytes(8))
        e.mu.mem_write(rec_ptr + 4, bytes([len(state["rects"]) & 0xFF]))
        return 0

    def on_rect(e):
        belt_id = e.arg(0)
        res_mode = e.arg(1)
        rect_ptr = e.arg(2)
        idx = e.arg(3)
        state["events"].append(("rect", belt_id, res_mode, idx))
        left, right, top, bottom = state["rects"][idx]
        e.mu.mem_write(rect_ptr, struct.pack("<iiii", left, right, top, bottom))
        return 0

    machine.hook(BELT_COPY, on_copy, 3)
    machine.hook(BELT_RECT, on_rect, 4)
    cases = build_cases(args.count, args.seed)
    run_suite(machine, state, cases)
    print(f"FUN_004987e0 (belt_hit_test_box): {len(cases)} cases ok")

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
