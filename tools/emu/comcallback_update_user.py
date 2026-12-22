#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_004480d0: find user in linked list at 0x798f34 and call FUN_00447fd0.

    cd tools/emu && .venv/bin/python comcallback_update_user.py \
        --exe /path/to/game.exe --mutation-check

Disassembly (0x004480d0..0x00448140, 113 bytes, thiscall RET 8, 1 callee):
- Inputs: ECX = flags/arg forwarded in EDX to callee, [EBP+8] = name C-string,
  [EBP+0xc] = text pointer.
- Walks singly-linked list headed at [0x798f34] (next pointer at node+0xb0),
  comparing C-string at node+4 against name.
- On first exact match: calls FUN_00447fd0(ECX=node, EDX=orig_ecx, EAX=text,
  stack0=name) (RET 4) and returns 1.
- If list is empty or no match is found: returns 0 without calling FUN_00447fd0.

# gaps-runs: 004480d0
"""

import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import (
    UC_X86_REG_EAX,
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
FUNC = 0x004480D0
CALLEE = 0x00447FD0
HEAD_ADDR = 0x00798F34
CALL_LIMIT = 50000

CLAIMS = (
    "invert_return_value",
    "case_insensitive_match",
    "match_only_first_node",
    "wrong_forwarded_edx",
    "wrong_forwarded_eax",
    "prefix_match_bug",
)


class CaseFailure(Exception):
    pass


def simulate(nodes, target_name, orig_ecx, text_ptr, name_ptr, claim=None):
    matched = None
    scan = nodes[:1] if claim == "match_only_first_node" else nodes
    for node_ptr, node_name in scan:
        if claim == "case_insensitive_match":
            ok = node_name.lower() == target_name.lower()
        elif claim == "prefix_match_bug":
            ok = node_name.startswith(target_name)
        else:
            ok = node_name == target_name
        if ok:
            matched = node_ptr
            break
    if matched is None:
        ret = 1 if claim == "invert_return_value" else 0
        return ret, []
    fwd_edx = (orig_ecx ^ 1) if claim == "wrong_forwarded_edx" else orig_ecx
    fwd_eax = (text_ptr ^ 4) if claim == "wrong_forwarded_eax" else text_ptr
    ret = 0 if claim == "invert_return_value" else 1
    return ret, [(matched, fwd_edx, fwd_eax, name_ptr)]


def fixed_cases():
    return [
        ([], b"Alice", 0x11, 0x30001000),
        ([b"Bob", b"Alice", b"Charlie"], b"Alice", 0x22, 0x30002000),
        ([b"alice", b"Alice2"], b"Alice", 0x33, 0x30003000),
        ([b"A", b"AB", b"ABC"], b"AB", 0x44, 0x30004000),
        ([b"", b"x"], b"", 0x55, 0x30005000),
        ([b"Alice", b"Alice"], b"Alice", 0x66, 0x30006000),
    ]


def build_cases(count, seed):
    rng = random.Random(seed)
    pool = [b"", b"a", b"ab", b"abc", b"Abc", b"abcd", b"hero", b"Hero", b"sorc1", b"sorc12"]
    cases = list(fixed_cases())
    while len(cases) < count:
        n = rng.randrange(0, 6)
        names = [rng.choice(pool) for _ in range(n)]
        target = rng.choice(pool)
        orig_ecx = rng.randrange(0, 0x100000000)
        text_ptr = rng.randrange(0x1000, 0x7FFF0000)
        cases.append((names, target, orig_ecx, text_ptr))
    return cases


def verify(machine, calls, node_pool, name_ptr, case, claim=None):
    names, target, orig_ecx, text_ptr = case
    mu = machine.mu
    mu.mem_write(name_ptr, target + b"\x00")
    nodes = []
    for i, nm in enumerate(names):
        ptr = node_pool[i]
        mu.mem_write(ptr + 4, nm + b"\x00")
        nxt = node_pool[i + 1] if i + 1 < len(names) else 0
        machine.view("comcallback_node", ptr).next = nxt
        nodes.append((ptr, nm))
    machine.w32(HEAD_ADDR, nodes[0][0] if nodes else 0)
    calls.clear()

    saved = {r: mu.reg_read(r) for r in (UC_X86_REG_EBX, UC_X86_REG_ESI, UC_X86_REG_EDI, UC_X86_REG_EBP)}
    esp0 = emu.STACK + emu.STACK_SIZE - 0x1000

    eax = machine.call(FUNC, name_ptr, text_ptr, ecx=orig_ecx, limit=CALL_LIMIT)

    want_ret, want_calls = simulate(nodes, target, orig_ecx, text_ptr, name_ptr, claim)
    diffs = []
    if eax != want_ret:
        diffs.append(f"eax={eax:#x} want {want_ret:#x}")
    if calls != want_calls:
        diffs.append(f"calls={calls} want {want_calls}")
    for r, v in saved.items():
        if mu.reg_read(r) != v:
            diffs.append(f"clobbered reg {r}")
    if mu.reg_read(UC_X86_REG_ESP) != esp0:
        diffs.append(f"ESP={mu.reg_read(UC_X86_REG_ESP):#x} want {esp0:#x}")
    if mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        diffs.append(f"EIP={mu.reg_read(UC_X86_REG_EIP):#x}")
    if diffs:
        raise CaseFailure("; ".join(diffs))


def run_suite(machine, calls, node_pool, name_ptr, cases, claim=None):
    for case in cases:
        verify(machine, calls, node_pool, name_ptr, case, claim)


def main():
    ap = argparse.ArgumentParser(description="Oracle for FUN_004480d0 (comcallback_update_user)")
    ap.add_argument("--exe", required=True, help="path to stock 1.14d Game.exe")
    ap.add_argument("--count", type=int, default=40, help="minimum total cases to run")
    ap.add_argument("--seed", type=int, default=20261222, help="PRNG seed")
    ap.add_argument("--mutation-check", action="store_true", help="verify planted model bugs fail")
    args = ap.parse_args()

    digest = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    if digest != GAME_SHA256:
        raise SystemExit(f"unexpected exe sha256: {digest}")

    machine = emu.Emu(args.exe)
    calls = []

    def on_callee(e):
        calls.append((
            e.mu.reg_read(UC_X86_REG_ECX),
            e.mu.reg_read(UC_X86_REG_EDX),
            e.mu.reg_read(UC_X86_REG_EAX),
            e.arg(0),
        ))
        return 0

    machine.hook(CALLEE, on_callee, 1)
    node_pool = [machine.alloc(0xC0) for _ in range(8)]
    name_ptr = machine.alloc(0x40)
    cases = build_cases(args.count, args.seed)
    run_suite(machine, calls, node_pool, name_ptr, cases)
    print(f"FUN_004480d0 (comcallback_update_user): {len(cases)} cases ok")

    if args.mutation_check:
        escaped = []
        for claim in CLAIMS:
            try:
                run_suite(machine, calls, node_pool, name_ptr, cases, claim=claim)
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
