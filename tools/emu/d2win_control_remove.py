#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_004f9310: D2Win control unlink.

    cd tools/emu && .venv/bin/python d2win_control_remove.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 004f9310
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
FUNC = 0x004F9310
LIST_APPEND = 0x004F9250
HEAD_GLOBAL = 0x007D55BC
G_CC = 0x007D55CC
G_C8 = 0x007D55C8
G_D4 = 0x007D55D4
G_E8 = 0x007D55E8
G_D0 = 0x007D55D0
CALL_LIMIT = 50000

CLAIMS = (
    "skip_clear_e8",
    "return_1_on_empty",
    "return_0_on_missing",
    "skip_head_unlink",
    "skip_mid_unlink",
    "skip_append_call",
)


class CaseFailure(Exception):
    pass


def simulate(case, node_addrs, claim=None):
    n_nodes, target_idx, g_match = case
    ctrl = node_addrs[target_idx] if target_idx < n_nodes else (node_addrs[-1] + 0x80)
    gcc = 0 if g_match[0] else 0x1111
    gc8 = 0 if g_match[1] else 0x2222
    gd4 = 0 if g_match[2] else 0x3333
    ge8 = 0x4444 if (not g_match[2] or claim == "skip_clear_e8") else 0
    gd0 = 0 if g_match[3] else 0x5555

    chain = [node_addrs[i] for i in range(n_nodes)]
    events = []
    if not chain:
        ret = 1 if claim == "return_1_on_empty" else 0
        return ret, (gcc, gc8, gd4, ge8, gd0), [], events

    if chain[0] == ctrl:
        if claim != "skip_head_unlink":
            chain = chain[1:]
        if claim != "skip_append_call":
            events.append(("append", ctrl))
        return 1, (gcc, gc8, gd4, ge8, gd0), chain, events

    if ctrl in chain:
        if claim != "skip_mid_unlink":
            chain = [x for x in chain if x != ctrl]
        if claim != "skip_append_call":
            events.append(("append", ctrl))
        return 1, (gcc, gc8, gd4, ge8, gd0), chain, events

    ret = 0 if claim == "return_0_on_missing" else 1
    return ret, (gcc, gc8, gd4, ge8, gd0), chain, events


def fixed_cases():
    # (n_nodes, target_idx, (m_cc, m_c8, m_d4, m_d0))
    return [
        (0, 0, (True, False, True, False)),
        (1, 0, (False, True, False, True)),
        (3, 0, (True, True, True, True)),
        (3, 1, (False, False, True, False)),
        (3, 2, (False, False, False, False)),
        (3, 5, (True, False, False, True)),
    ]


def build_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    while len(cases) < count:
        n = rng.randint(0, 5)
        t = rng.randint(0, n + 1)
        g = tuple(rng.choice((True, False)) for _ in range(4))
        cases.append((n, t, g))
    return cases


def verify(machine, state, node_addrs, case, claim=None):
    n_nodes, target_idx, g_match = case
    ctrl = node_addrs[target_idx] if target_idx < n_nodes else (node_addrs[-1] + 0x80)
    mu = machine.mu

    for i in range(n_nodes):
        nxt = node_addrs[i + 1] if i + 1 < n_nodes else 0
        mu.mem_write(node_addrs[i] + 0x3C, struct.pack("<I", nxt))
    head = node_addrs[0] if n_nodes > 0 else 0
    mu.mem_write(HEAD_GLOBAL, struct.pack("<I", head))
    mu.mem_write(G_CC, struct.pack("<I", ctrl if g_match[0] else 0x1111))
    mu.mem_write(G_C8, struct.pack("<I", ctrl if g_match[1] else 0x2222))
    mu.mem_write(G_D4, struct.pack("<I", ctrl if g_match[2] else 0x3333))
    mu.mem_write(G_E8, struct.pack("<I", 0x4444))
    mu.mem_write(G_D0, struct.pack("<I", ctrl if g_match[3] else 0x5555))
    state["events"].clear()

    saved = {r: mu.reg_read(r) for r in (UC_X86_REG_EBX, UC_X86_REG_ESI, UC_X86_REG_EDI, UC_X86_REG_EBP)}
    esp0 = emu.STACK + emu.STACK_SIZE - 0x1000

    ret = machine.call(FUNC, ctrl, limit=CALL_LIMIT)

    got_globals = tuple(
        struct.unpack("<I", mu.mem_read(a, 4))[0]
        for a in (G_CC, G_C8, G_D4, G_E8, G_D0)
    )
    got_chain = []
    cur = struct.unpack("<I", mu.mem_read(HEAD_GLOBAL, 4))[0]
    while cur != 0 and len(got_chain) < 10:
        got_chain.append(cur)
        cur = struct.unpack("<I", mu.mem_read(cur + 0x3C, 4))[0]

    want_ret, want_globals, want_chain, want_events = simulate(case, node_addrs, claim)
    diffs = []
    if ret != want_ret:
        diffs.append(f"ret={ret} want {want_ret}")
    if got_globals != want_globals:
        diffs.append(f"globals={got_globals} want {want_globals}")
    if got_chain != want_chain:
        diffs.append(f"chain={got_chain} want {want_chain}")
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


def run_suite(machine, state, node_addrs, cases, claim=None):
    for case in cases:
        verify(machine, state, node_addrs, case, claim)


def main():
    ap = argparse.ArgumentParser(description="Oracle for FUN_004f9310 (d2win_control_remove)")
    ap.add_argument("--exe", required=True, help="path to stock 1.14d Game.exe")
    ap.add_argument("--count", type=int, default=40, help="minimum total cases to run")
    ap.add_argument("--seed", type=int, default=20261222, help="PRNG seed")
    ap.add_argument("--mutation-check", action="store_true", help="verify planted model bugs fail")
    args = ap.parse_args()

    digest = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    if digest != GAME_SHA256:
        raise SystemExit(f"unexpected exe sha256: {digest}")

    machine = emu.Emu(args.exe)
    base = machine.alloc(0x400)
    node_addrs = [base + i * 0x50 for i in range(6)]
    state = {"events": []}

    def on_append(e):
        state["events"].append(("append", e.mu.reg_read(UC_X86_REG_ECX)))
        return 0

    machine.hook(LIST_APPEND, on_append, 0)
    cases = build_cases(args.count, args.seed)
    run_suite(machine, state, node_addrs, cases)
    print(f"FUN_004f9310 (d2win_control_remove): {len(cases)} cases ok")

    if args.mutation_check:
        escaped = []
        for claim in CLAIMS:
            try:
                run_suite(machine, state, node_addrs, cases, claim=claim)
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
