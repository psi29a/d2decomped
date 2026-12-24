#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_00418980: Storm SFile TSList unlink-all template instantiation.

    cd tools/emu && .venv/bin/python sfile_list_unlink_all_2.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 00418980
"""

import argparse
import hashlib
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x00418980
MAX_NODES = 6
CALL_LIMIT = 40000

CLAIMS = (
    "stop_after_one_node",
    "skip_zero_node_prev",
    "skip_zero_node_next",
    "wrong_empty_head_next",
    "wrong_empty_head_prev",
    "mutate_empty_list",
)


def fixed_cases():
    return [0, 1, 2, 3, 5]


def gen_cases(count, seed):
    rng = random.Random(seed)
    return [rng.randint(0, MAX_NODES) for _ in range(count)]


def model(n, list_addr, nodes, defect=None):
    term = list_addr + 4
    not_term = (~term) & 0xFFFFFFFF
    if n == 0:
        if defect == "mutate_empty_list":
            return (0, 0, ())
        return (term, not_term, ())
    if defect == "stop_after_one_node" and n > 1:
        head_prev = nodes[n - 1]
        head_next = nodes[1]
        node_states = [(0, 0)] + [
            (term if i == 1 else nodes[i - 1], not_term if i == n - 1 else nodes[i + 1])
            for i in range(1, n)
        ]
        return (head_prev, head_next, tuple(node_states))
    head_prev = 0 if defect == "wrong_empty_head_prev" else term
    head_next = 0 if defect == "wrong_empty_head_next" else not_term
    node_states = []
    for i in range(n):
        p = (term if i == 0 else nodes[i - 1]) if defect == "skip_zero_node_prev" else 0
        nx = (not_term if i == n - 1 else nodes[i + 1]) if defect == "skip_zero_node_next" else 0
        node_states.append((p, nx))
    return (head_prev, head_next, tuple(node_states))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x418980)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    list_addr = machine.alloc(0x20)
    nodes = [machine.alloc(0x20) for _ in range(MAX_NODES)]
    term = list_addr + 4
    not_term = (~term) & 0xFFFFFFFF

    cases = fixed_cases() + gen_cases(args.count, args.seed)
    actuals = []
    for n in cases:
        if n == 0:
            machine.w32(term, term)
            machine.w32(term + 4, not_term)
        else:
            machine.w32(term, nodes[n - 1])
            machine.w32(term + 4, nodes[0])
            for i in range(n):
                prev_ptr = term if i == 0 else nodes[i - 1]
                next_ptr = not_term if i == n - 1 else nodes[i + 1]
                machine.w32(nodes[i], prev_ptr)
                machine.w32(nodes[i] + 4, next_ptr)
        machine.call(FUNC, ecx=list_addr, limit=CALL_LIMIT)
        node_states = tuple((machine.r32(nodes[i]), machine.r32(nodes[i] + 4)) for i in range(n))
        actuals.append((machine.r32(term), machine.r32(term + 4), node_states))

    for idx, (n, act) in enumerate(zip(cases, actuals, strict=True)):
        exp = model(n, list_addr, nodes)
        assert act == exp, f"case {idx} (n={n}) mismatch: actual={act} expected={exp}"

    if args.mutation_check:
        for defect in CLAIMS:
            caught = any(
                act != model(n, list_addr, nodes, defect=defect)
                for n, act in zip(cases, actuals, strict=True)
            )
            assert caught, f"mutation not caught: {defect}"

    print(
        f"OK: {len(cases)} cases, {len(CLAIMS)} mutations"
        if args.mutation_check
        else f"OK: {len(cases)} cases"
    )


if __name__ == "__main__":
    main()
