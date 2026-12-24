#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_00418900: Empty a Storm TSExplicitList by unlinking head nodes until sentinel.

    cd tools/emu && .venv/bin/python ts_explicit_list_clear.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 00418900
"""

import argparse
import hashlib
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x00418900
CALL_LIMIT = 50000

CLAIMS = (
    "stop_after_one_node",
    "skip_zero_next_on_node",
    "skip_zero_prev_on_node",
    "wrong_final_head",
    "wrong_sentinel_prev",
    "treat_zero_head_as_nonempty",
)


def model(n_nodes, empty_zero, defect=None):
    if n_nodes == 0:
        if empty_zero:
            head_ok = False if defect == "treat_zero_head_as_nonempty" else True
            return (head_ok, True, ())
        return (True, True, ())
    if defect == "stop_after_one_node" and n_nodes > 1:
        head_ok = False
        nodes = tuple((0, 0) if i == 0 else (1, 1) for i in range(n_nodes))
        return (head_ok, False, nodes)
    head_ok = False if defect == "wrong_final_head" else True
    sent_prev_ok = False if defect == "wrong_sentinel_prev" else True
    n_next = 1 if defect == "skip_zero_next_on_node" else 0
    n_prev = 1 if defect == "skip_zero_prev_on_node" else 0
    return (head_ok, sent_prev_ok, tuple((n_next, n_prev) for _ in range(n_nodes)))


def fixed_cases():
    return [
        (0, True),
        (0, False),
        (1, False),
        (2, False),
        (3, False),
        (5, False),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    for _ in range(count):
        n = rng.randrange(0, 7)
        ez = rng.choice((False, True)) if n == 0 else False
        cases.append((n, ez))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x418900)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    slab = machine.alloc(0x200)
    lst = slab + 0x00
    head_slot = lst + 0x08
    node_base = slab + 0x40

    cases = gen_cases(args.count, args.seed)
    # Map one page at 0x80010000 for negative-signed sentinel node
    sent_va = 0x80010000
    machine.mu.mem_map(sent_va, 0x1000)

    actuals = []
    for n_nodes, empty_zero in cases:
        neg_head = (~head_slot) & 0xFFFFFFFF
        if n_nodes == 0:
            init_h = 0 if empty_zero else sent_va
            machine.w32(head_slot, init_h)
            machine.call(FUNC, ecx=lst, limit=CALL_LIMIT)
            actuals.append((machine.r32(head_slot) == init_h, True, ()))
            continue

        nodes = [node_base + i * 0x10 for i in range(n_nodes)]
        machine.w32(head_slot, nodes[0])
        for i, na in enumerate(nodes):
            nxt = nodes[i + 1] if i + 1 < n_nodes else sent_va
            prv = neg_head if i == 0 else nodes[i - 1]
            machine.w32(na, nxt)
            machine.w32(na + 4, prv)
        machine.w32(sent_va, 0)
        machine.w32(sent_va + 4, nodes[-1])

        machine.call(FUNC, ecx=lst, limit=CALL_LIMIT)
        head_ok = machine.r32(head_slot) == sent_va
        sent_prev_ok = machine.r32(sent_va + 4) == neg_head
        node_states = tuple(
            (0 if machine.r32(na) == 0 else 1, 0 if machine.r32(na + 4) == 0 else 1)
            for na in nodes
        )
        actuals.append((head_ok, sent_prev_ok, node_states))

    for idx, (c, act) in enumerate(zip(cases, actuals, strict=True)):
        exp = model(*c)
        assert act == exp, f"case {idx} mismatch: actual={act} expected={exp}"

    if args.mutation_check:
        for defect in CLAIMS:
            caught = any(
                act != model(*c, defect=defect)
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
