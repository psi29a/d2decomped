#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_00438ea0: Character-select list teardown.

    cd tools/emu && .venv/bin/python charsel_list_clear.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 00438ea0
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
FUNC = 0x00438EA0
COMP_REL = 0x005041B0
MEM_FREE = 0x0040B3C0
SRC_FILE = 0x006D4DBC
G_HEAD = 0x00779DBC
G_CUR = 0x00779DC0
G_CNT = 0x00779DC4
G_OFF = 0x00779DC8
G_D8 = 0x00779DD8
CALL_LIMIT = 50000

CLAIMS = (
    "wrong_list_line",
    "wrong_cur_line",
    "skip_cur_flag_check",
    "skip_zero_globals",
    "skip_cur_zero",
    "wrong_release_flag",
)


class CaseFailure(Exception):
    pass


def simulate(case, node_addrs, cur_addr, claim=None):
    comps, has_cur, cur_flag, cur_comp = case
    events = []
    rel_flag = 0 if claim == "wrong_release_flag" else 1
    list_line = 0x519 if claim == "wrong_list_line" else 0x518
    for i, comp in enumerate(comps):
        events.append(("rel", comp, rel_flag))
        events.append(("free", node_addrs[i], SRC_FILE, list_line, 0))
    if has_cur:
        if cur_flag == 0 or claim == "skip_cur_flag_check":
            events.append(("rel", cur_comp, rel_flag))
        cur_line = 0x2A2 if claim == "wrong_cur_line" else 0x2A1
        events.append(("free", cur_addr, SRC_FILE, cur_line, 0))
    want_globals = (
        (1, 1, 1, 1) if claim == "skip_zero_globals" else (0, 0, 0, 0)
    )
    want_cur = cur_addr if (has_cur and claim == "skip_cur_zero") else 0
    return want_globals, want_cur, events


def fixed_cases():
    # (list_comps, has_cur, cur_flag, cur_comp)
    return [
        ([], False, 0, 0),
        ([0x1001], False, 0, 0),
        ([0x1001, 0x1002, 0x1003], False, 0, 0),
        ([], True, 0, 0x2001),
        ([], True, 1, 0x2002),
        ([0x1010, 0x1020], True, 0, 0x2003),
    ]


def build_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    while len(cases) < count:
        n = rng.randint(0, 4)
        comps = [rng.randrange(0x1000, 0x9000) for _ in range(n)]
        cases.append((
            comps,
            rng.choice((True, False)),
            rng.choice((0, 1, 2)),
            rng.randrange(0x1000, 0x9000),
        ))
    return cases


def verify(machine, state, node_addrs, cur_addr, case, claim=None):
    comps, has_cur, cur_flag, cur_comp = case
    mu = machine.mu
    for i, comp in enumerate(comps):
        nxt = node_addrs[i + 1] if i + 1 < len(comps) else 0
        mu.mem_write(node_addrs[i] + 0x338, struct.pack("<I", comp))
        mu.mem_write(node_addrs[i] + 0x34C, struct.pack("<I", nxt))
    mu.mem_write(G_HEAD, struct.pack("<I", node_addrs[0] if comps else 0))
    mu.mem_write(G_CNT, struct.pack("<I", 7))
    mu.mem_write(G_OFF, struct.pack("<I", 3))
    mu.mem_write(G_D8, struct.pack("<I", 9))
    if has_cur:
        mu.mem_write(cur_addr + 0x334, struct.pack("<II", cur_flag, cur_comp))
        mu.mem_write(G_CUR, struct.pack("<I", cur_addr))
    else:
        mu.mem_write(G_CUR, struct.pack("<I", 0))
    state["events"].clear()

    saved = {r: mu.reg_read(r) for r in (UC_X86_REG_EBX, UC_X86_REG_ESI, UC_X86_REG_EDI, UC_X86_REG_EBP)}
    esp0 = emu.STACK + emu.STACK_SIZE - 0x1000

    machine.call(FUNC, limit=CALL_LIMIT)

    got_globals = tuple(
        struct.unpack("<I", mu.mem_read(a, 4))[0]
        for a in (G_HEAD, G_CNT, G_OFF, G_D8)
    )
    got_cur = struct.unpack("<I", mu.mem_read(G_CUR, 4))[0]
    want_globals, want_cur, want_events = simulate(case, node_addrs, cur_addr, claim)
    diffs = []
    if got_globals != want_globals:
        diffs.append(f"globals={got_globals} want {want_globals}")
    if got_cur != want_cur:
        diffs.append(f"cur={got_cur:#x} want {want_cur:#x}")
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


def run_suite(machine, state, node_addrs, cur_addr, cases, claim=None):
    for case in cases:
        verify(machine, state, node_addrs, cur_addr, case, claim)


def main():
    ap = argparse.ArgumentParser(description="Oracle for FUN_00438ea0 (charsel_list_clear)")
    ap.add_argument("--exe", required=True, help="path to stock 1.14d Game.exe")
    ap.add_argument("--count", type=int, default=40, help="minimum total cases to run")
    ap.add_argument("--seed", type=int, default=20261222, help="PRNG seed")
    ap.add_argument("--mutation-check", action="store_true", help="verify planted model bugs fail")
    args = ap.parse_args()

    digest = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    if digest != GAME_SHA256:
        raise SystemExit(f"unexpected exe sha256: {digest}")

    machine = emu.Emu(args.exe)
    base = machine.alloc(0x1800)
    node_addrs = [base + i * 0x400 for i in range(4)]
    cur_addr = base + 4 * 0x400
    state = {"events": []}

    def on_rel(e):
        state["events"].append(("rel", e.arg(0), e.arg(1)))
        return 0

    def on_free(e):
        state["events"].append((
            "free",
            e.mu.reg_read(UC_X86_REG_ECX),
            e.mu.reg_read(UC_X86_REG_EDX),
            e.arg(0),
            e.arg(1),
        ))
        return 0

    machine.hook(COMP_REL, on_rel, 2)
    machine.hook(MEM_FREE, on_free, 2)
    cases = build_cases(args.count, args.seed)
    run_suite(machine, state, node_addrs, cur_addr, cases)
    print(f"FUN_00438ea0 (charsel_list_clear): {len(cases)} cases ok")

    if args.mutation_check:
        escaped = []
        for claim in CLAIMS:
            try:
                run_suite(machine, state, node_addrs, cur_addr, cases, claim=claim)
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
