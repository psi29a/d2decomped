#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_00540ea0: Release unit event nodes matching byte [node] == event_type and [node+0x2c] == arg.

    cd tools/emu && .venv/bin/python unit_event_list_drop_by_type_and_arg.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 00540ea0
"""

import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDI, UC_X86_REG_ESI

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x00540EA0
GET_HEAD = 0x00553980
RELEASE_NODE = 0x00540CD0
NODE_STRIDE = 0x40
CALL_LIMIT = 20000

CLAIMS = (
    "skip_type_check",
    "skip_match_2c_check",
    "read_type_as_dword",
    "stop_after_first_match",
    "wrong_next_offset",
    "pass_wrong_ctx_edi",
)


def model(ctx, unit, nodes, want_type, want_arg, node_addrs, defect=None):
    events = [("head", unit)]
    if not nodes:
        return tuple(events)
    for idx, (word0, arg2c) in enumerate(nodes):
        if defect == "wrong_next_offset" and idx > 0:
            break
        t_val = word0 if defect == "read_type_as_dword" else (word0 & 0xFF)
        type_ok = True if defect == "skip_type_check" else (t_val == want_type)
        arg_ok = True if defect == "skip_match_2c_check" else (arg2c == want_arg)
        if type_ok and arg_ok:
            edi = 0 if defect == "pass_wrong_ctx_edi" else ctx
            events.append(("release", node_addrs[idx], edi))
            if defect == "stop_after_first_match":
                break
    return tuple(events)


def fixed_cases():
    return [
        (0x100, 0x200, (), 5, 0x11),
        (0x100, 0x200, ((0x00000005, 0x11),), 5, 0x11),
        (0x100, 0x200, ((0x00FF0005, 0x11), (0x00000005, 0x22), (0x00000006, 0x11), (0x00000005, 0x11)), 5, 0x11),
        (0x300, 0x400, ((0x00000001, 0x99), (0x00000002, 0x99)), 2, 0x99),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    for _ in range(count):
        n = rng.randint(0, 5)
        want_t = rng.choice((1, 2, 5, 9))
        want_a = rng.choice((0x11, 0x22, 0x33))
        nodes = []
        for _ in range(n):
            b0 = rng.choice((want_t, want_t, rng.randint(0, 15)))
            hi = rng.choice((0, 0x123400))
            a = rng.choice((want_a, want_a, 0x99))
            nodes.append((hi | b0, a))
        cases.append((
            rng.randint(1, 0x7FFFFFFF),
            rng.randint(1, 0x7FFFFFFF),
            tuple(nodes),
            want_t,
            want_a,
        ))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x540EA0)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    pool = machine.alloc(6 * NODE_STRIDE)
    node_addrs = [pool + i * NODE_STRIDE for i in range(6)]
    state = {"events": [], "head": 0}

    def on_head(e):
        state["events"].append(("head", e.mu.reg_read(UC_X86_REG_ECX)))
        return state["head"]

    def on_release(e):
        state["events"].append((
            "release",
            e.mu.reg_read(UC_X86_REG_ESI),
            e.mu.reg_read(UC_X86_REG_EDI),
        ))
        return 0

    machine.hook(GET_HEAD, on_head, 0)
    machine.hook(RELEASE_NODE, on_release, 0)

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for ctx, unit, nodes, want_t, want_a in cases:
        for i, (w0, a2c) in enumerate(nodes):
            addr = node_addrs[i]
            nxt = node_addrs[i + 1] if i + 1 < len(nodes) else 0
            machine.w32(addr, w0)
            node_view = machine.view("unit_event_node", addr)
            node_view.prev = 0
            node_view.next = nxt
            node_view.match_arg = a2c
        state["head"] = node_addrs[0] if nodes else 0
        state["events"].clear()
        machine.call(FUNC, want_t, want_a, ecx=ctx, edx=unit, limit=CALL_LIMIT)
        actuals.append(tuple(state["events"]))

    for idx, (c, act) in enumerate(zip(cases, actuals, strict=True)):
        exp = model(*c, node_addrs)
        assert act == exp, f"case {idx} mismatch: actual={act} expected={exp}"

    if args.mutation_check:
        for defect in CLAIMS:
            caught = any(
                act != model(*c, node_addrs, defect=defect)
                for c, act in zip(cases, actuals, strict=True)
            )
            assert caught, f"mutation not caught: {defect}"

    print(
        f"OK: {len(cases)} cases, {len(CLAIMS)} mutations"
        if args.mutation_check
        else f"OK: {len(cases)} cases"
    )


if __name__ == "__main__":
    main()
