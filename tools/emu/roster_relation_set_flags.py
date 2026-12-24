#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_004dc4c0: Roster relation flag setter.

    cd tools/emu && .venv/bin/python roster_relation_set_flags.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 004dc4c0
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
FUNC = 0x004DC4C0
LOOKUP = 0x0047A310
CALL_LIMIT = 50000

CLAIMS = (
    "allow_self_id",
    "overwrite_full_dword",
    "or_without_clear_low16",
    "only_check_head",
    "wrong_lookup_arg",
    "truncate_flags_16",
)


class CaseFailure(Exception):
    pass


def simulate(case, claim=None):
    id_a, id_b, flags, has_slot, nodes = case
    arg = (id_a ^ 1) if claim == "wrong_lookup_arg" else id_a
    events = [("lookup", arg)]
    out_nodes = list(nodes)
    if not has_slot:
        return out_nodes, events
    if id_a == id_b and claim != "allow_self_id":
        return out_nodes, events
    for i, (nid, val) in enumerate(out_nodes):
        if i > 0 and claim == "only_check_head":
            break
        if nid == id_b:
            fl = (flags & 0xFFFF) if claim == "truncate_flags_16" else flags
            if claim == "overwrite_full_dword":
                new_val = fl
            elif claim == "or_without_clear_low16":
                new_val = (val | fl) & 0xFFFFFFFF
            else:
                new_val = ((val & 0xFFFF0000) | fl) & 0xFFFFFFFF
            out_nodes[i] = (nid, new_val)
            break
    return out_nodes, events


def fixed_cases():
    # (id_a, id_b, flags, has_slot, [(nid, val), ...])
    return [
        (1, 2, 0x00040005, True, [(3, 0x12345678), (2, 0x00A000FF)]),
        (1, 1, 0x00000007, True, [(1, 0x00020001)]),
        (5, 9, 0x00010002, False, [(9, 0x000000FF)]),
        (5, 9, 0x00010002, True, []),
        (10, 20, 0x00080003, True, [(20, 0x000100F0), (30, 0x00020002)]),
        (10, 99, 0x00000001, True, [(20, 0x000100F0), (30, 0x00020002)]),
    ]


def build_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    while len(cases) < count:
        n = rng.randint(0, 5)
        ids = rng.sample(range(1, 50), n)
        nodes = [(nid, rng.randrange(0, 0x100000000)) for nid in ids]
        id_a = rng.randint(1, 50)
        id_b = rng.choice([id_a] + ids + [rng.randint(1, 50)])
        flags = rng.randrange(0, 0x100000000)
        has_slot = rng.random() > 0.15
        cases.append((id_a, id_b, flags, has_slot, nodes))
    return cases


def verify(machine, state, slot_ptr, node_base, case, claim=None):
    id_a, id_b, flags, has_slot, nodes = case
    mu = machine.mu
    node_addrs = []
    for i, (nid, val) in enumerate(nodes):
        addr = node_base + i * 0x10
        nxt = node_base + (i + 1) * 0x10 if i + 1 < len(nodes) else 0
        mu.mem_write(addr, struct.pack("<III", nid, val, nxt))
        node_addrs.append(addr)
    head = node_addrs[0] if node_addrs else 0
    mu.mem_write(slot_ptr, struct.pack("<I", head))
    state["events"].clear()
    state["ret"] = slot_ptr if has_slot else 0

    saved = {r: mu.reg_read(r) for r in (UC_X86_REG_EBX, UC_X86_REG_ESI, UC_X86_REG_EDI, UC_X86_REG_EBP)}
    esp0 = emu.STACK + emu.STACK_SIZE - 0x1000

    machine.call(FUNC, flags, ecx=id_a, edx=id_b, limit=CALL_LIMIT)

    got_nodes = []
    for addr in node_addrs:
        nid, val = struct.unpack("<II", mu.mem_read(addr, 8))
        got_nodes.append((nid, val))
    want_nodes, want_events = simulate(case, claim)
    diffs = []
    if got_nodes != want_nodes:
        diffs.append(f"nodes={got_nodes} want {want_nodes}")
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


def run_suite(machine, state, slot_ptr, node_base, cases, claim=None):
    for case in cases:
        verify(machine, state, slot_ptr, node_base, case, claim)


def main():
    ap = argparse.ArgumentParser(description="Oracle for FUN_004dc4c0 (roster_relation_set_flags)")
    ap.add_argument("--exe", required=True, help="path to stock 1.14d Game.exe")
    ap.add_argument("--count", type=int, default=40, help="minimum total cases to run")
    ap.add_argument("--seed", type=int, default=20261222, help="PRNG seed")
    ap.add_argument("--mutation-check", action="store_true", help="verify planted model bugs fail")
    args = ap.parse_args()

    digest = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    if digest != GAME_SHA256:
        raise SystemExit(f"unexpected exe sha256: {digest}")

    machine = emu.Emu(args.exe)
    slot_ptr = machine.alloc(0x10)
    node_base = machine.alloc(0x100)
    state = {"events": [], "ret": 0}

    def on_lookup(e):
        state["events"].append(("lookup", e.mu.reg_read(UC_X86_REG_ECX)))
        return state["ret"]

    machine.hook(LOOKUP, on_lookup, 0)
    cases = build_cases(args.count, args.seed)
    run_suite(machine, state, slot_ptr, node_base, cases)
    print(f"FUN_004dc4c0 (roster_relation_set_flags): {len(cases)} cases ok")

    if args.mutation_check:
        escaped = []
        for claim in CLAIMS:
            try:
                run_suite(machine, state, slot_ptr, node_base, cases, claim=claim)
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
