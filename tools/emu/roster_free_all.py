#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_004794b0: Free primary (0x7bb5c0) and secondary (0x7bb5c4) roster lists.

    cd tools/emu && .venv/bin/python roster_free_all.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 004794b0
"""

import argparse
import hashlib
import random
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
FUNC = 0x004794B0
FREE_CHAIN = 0x004DC2B0
MEM_FREE = 0x0040B3C0
HEAD_PRIMARY = 0x007BB5C0
HEAD_SECONDARY = 0x007BB5C4
FILE_STR = 0x006D7268
CALL_LIMIT = 50000

CLAIMS = (
    "skip_primary_list",
    "skip_secondary_list",
    "wrong_primary_line",
    "wrong_secondary_line",
    "skip_sublist_free",
    "keep_head_nonzero",
)


class CaseFailure(Exception):
    pass


def build_list(machine, pool, offset, specs):
    head = 0
    nodes = []
    for chain_val, sub_count in reversed(specs):
        node_addr = pool + offset
        offset += 0x90
        machine.mu.mem_write(node_addr, b"\x00" * 0x90)
        sub_head = 0
        subs = []
        for _ in range(sub_count):
            sub_addr = pool + offset
            offset += 0x10
            machine.mu.mem_write(sub_addr, b"\x00" * 0x10)
            machine.view("roster_subnode", sub_addr).next = sub_head
            sub_head = sub_addr
            subs.append(sub_addr)
        subs.reverse()
        node = machine.view("roster_node", node_addr)
        node.chain, node.sublist, node.next = chain_val, sub_head, head
        head = node_addr
        nodes.append((node_addr, chain_val, subs))
    nodes.reverse()
    return head, nodes, offset


def simulate(p_nodes, s_nodes, claim=None):
    events = []
    if claim != "skip_primary_list":
        p_line = 0x159 if claim == "wrong_primary_line" else 0x14D
        for node_addr, chain_val, subs in p_nodes:
            events.append(("chain", chain_val))
            if claim != "skip_sublist_free":
                for sub_addr in subs:
                    events.append(("free", sub_addr, FILE_STR, 0x110, 0))
            events.append(("free", node_addr, FILE_STR, p_line, 0))
    if claim != "skip_secondary_list":
        s_line = 0x14D if claim == "wrong_secondary_line" else 0x159
        for node_addr, chain_val, subs in s_nodes:
            events.append(("chain", chain_val))
            if claim != "skip_sublist_free":
                for sub_addr in subs:
                    events.append(("free", sub_addr, FILE_STR, 0x110, 0))
            events.append(("free", node_addr, FILE_STR, s_line, 0))
    want_heads = (1, 1) if claim == "keep_head_nonzero" else (0, 0)
    return events, want_heads


def fixed_cases():
    return [
        ([], []),
        ([(0x1111, 0)], []),
        ([], [(0x2222, 1)]),
        ([(0x3333, 2), (0, 1)], [(0x4444, 0), (0x5555, 2)]),
    ]


def build_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    while len(cases) < count:
        n1 = rng.randrange(0, 4)
        n2 = rng.randrange(0, 4)
        p = [(rng.choice((0, rng.randrange(0x1000, 0x9000))), rng.randrange(0, 4)) for _ in range(n1)]
        s = [(rng.choice((0, rng.randrange(0x1000, 0x9000))), rng.randrange(0, 4)) for _ in range(n2)]
        cases.append((p, s))
    return cases


def verify(machine, state, pool, case, claim=None):
    p_spec, s_spec = case
    mu = machine.mu
    p_head, p_nodes, off = build_list(machine, pool, 0, p_spec)
    s_head, s_nodes, _ = build_list(machine, pool, off, s_spec)
    machine.w32(HEAD_PRIMARY, p_head)
    machine.w32(HEAD_SECONDARY, s_head)
    state["events"].clear()

    saved = {r: mu.reg_read(r) for r in (UC_X86_REG_EBX, UC_X86_REG_ESI, UC_X86_REG_EDI, UC_X86_REG_EBP)}
    esp0 = emu.STACK + emu.STACK_SIZE - 0x1000

    machine.call(FUNC, limit=CALL_LIMIT)

    want_events, want_heads = simulate(p_nodes, s_nodes, claim)
    diffs = []
    if state["events"] != want_events:
        diffs.append(f"events={state['events']} want {want_events}")
    got_heads = (machine.r32(HEAD_PRIMARY), machine.r32(HEAD_SECONDARY))
    if got_heads != want_heads:
        diffs.append(f"heads={got_heads} want {want_heads}")
    for node_addr, _, _ in p_nodes + s_nodes:
        node = machine.view("roster_node", node_addr)
        if node.chain != 0 or node.sublist != 0:
            diffs.append(f"node {node_addr:#x} fields not cleared")
    for r, v in saved.items():
        if mu.reg_read(r) != v:
            diffs.append(f"clobbered reg {r}")
    if mu.reg_read(UC_X86_REG_ESP) != esp0:
        diffs.append(f"ESP={mu.reg_read(UC_X86_REG_ESP):#x} want {esp0:#x}")
    if mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        diffs.append(f"EIP={mu.reg_read(UC_X86_REG_EIP):#x}")
    if diffs:
        raise CaseFailure("; ".join(diffs))


def run_suite(machine, state, pool, cases, claim=None):
    for case in cases:
        verify(machine, state, pool, case, claim)


def main():
    ap = argparse.ArgumentParser(description="Oracle for FUN_004794b0 (roster_free_all)")
    ap.add_argument("--exe", required=True, help="path to stock 1.14d Game.exe")
    ap.add_argument("--count", type=int, default=40, help="minimum total cases to run")
    ap.add_argument("--seed", type=int, default=20261222, help="PRNG seed")
    ap.add_argument("--mutation-check", action="store_true", help="verify planted model bugs fail")
    args = ap.parse_args()

    digest = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    if digest != GAME_SHA256:
        raise SystemExit(f"unexpected exe sha256: {digest}")

    machine = emu.Emu(args.exe)
    pool = machine.alloc(0x2000)
    state = {"events": []}

    def on_chain(e):
        state["events"].append(("chain", e.mu.reg_read(UC_X86_REG_ECX)))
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

    machine.hook(FREE_CHAIN, on_chain, 0)
    machine.hook(MEM_FREE, on_free, 2)
    cases = build_cases(args.count, args.seed)
    run_suite(machine, state, pool, cases)
    print(f"FUN_004794b0 (roster_free_all): {len(cases)} cases ok")

    if args.mutation_check:
        escaped = []
        for claim in CLAIMS:
            try:
                run_suite(machine, state, pool, cases, claim=claim)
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
