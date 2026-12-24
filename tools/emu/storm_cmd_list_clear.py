#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_006c4760: Unlink and free every node in a Storm CMDDEF intrusive TSList.

    cd tools/emu && .venv/bin/python storm_cmd_list_clear.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 006c4760
"""

import argparse
import hashlib
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x006C4760
SMEM_FREE = 0x00412650
TAG_CMDDEF = 0x0074C47C
CALL_LIMIT = 40000

CLAIMS = (
    "skip_last_node",
    "wrong_free_tag",
    "wrong_free_line",
    "skip_zero_node_links",
    "reverse_free_order",
    "leave_head_non_terminator",
)


def model(node_addrs, term_addr, defect=None):
    addrs = list(node_addrs)
    if defect == "skip_last_node" and addrs:
        addrs = addrs[:-1]
    if defect == "reverse_free_order":
        addrs = list(reversed(addrs))
    tag = (TAG_CMDDEF + 1) if defect == "wrong_free_tag" else TAG_CMDDEF
    line = 0xFFFFFFFD if defect == "wrong_free_line" else 0xFFFFFFFE
    frees = tuple((a, tag, line, 0) for a in addrs)
    links_zeroed = False if (defect == "skip_zero_node_links" and node_addrs) else True
    end_head = 0 if (defect == "leave_head_non_terminator" and node_addrs) else ((~term_addr) & 0xFFFFFFFF)
    return frees, links_zeroed, end_head, term_addr


def fixed_cases(pool_nodes):
    return [
        (),
        (pool_nodes[0],),
        (pool_nodes[0], pool_nodes[1]),
        (pool_nodes[0], pool_nodes[1], pool_nodes[2]),
        (pool_nodes[2], pool_nodes[0], pool_nodes[3], pool_nodes[1]),
    ]


def gen_cases(count, seed, pool_nodes):
    rng = random.Random(seed)
    cases = list(fixed_cases(pool_nodes))
    for _ in range(count):
        n = rng.randint(0, len(pool_nodes))
        picked = tuple(rng.sample(pool_nodes, n))
        cases.append(picked)
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x6C4760)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    list_head = machine.alloc(0x20)
    term = list_head + 4
    pool_nodes = [machine.alloc(0x20) for _ in range(6)]
    frees = []

    def hook_free(e):
        frees.append((e.arg(0), e.arg(1), e.arg(2), e.arg(3)))
        return 1

    machine.hook(SMEM_FREE, hook_free, 4)

    cases = gen_cases(args.count, args.seed, pool_nodes)
    actuals = []
    for node_addrs in cases:
        frees.clear()
        machine.w32(list_head + 0x00, 0)
        if not node_addrs:
            machine.w32(term + 0x00, term)
            machine.w32(term + 0x04, (~term) & 0xFFFFFFFF)
        else:
            machine.w32(term + 0x00, node_addrs[-1])
            machine.w32(term + 0x04, node_addrs[0])
            for i, na in enumerate(node_addrs):
                prev_p = term if i == 0 else node_addrs[i - 1]
                next_p = ((~term) & 0xFFFFFFFF) if i == len(node_addrs) - 1 else node_addrs[i + 1]
                machine.w32(na + 0x00, prev_p)
                machine.w32(na + 0x04, next_p)
        machine.call(FUNC, ecx=list_head, limit=CALL_LIMIT)
        links_zeroed = all(machine.r32(na) == 0 and machine.r32(na + 4) == 0 for na in node_addrs)
        actuals.append((tuple(frees), links_zeroed, machine.r32(term + 4), machine.r32(term)))

    for idx, (c, act) in enumerate(zip(cases, actuals, strict=True)):
        exp = model(c, term)
        assert act == exp, f"case {idx} mismatch: actual={act} expected={exp}"

    if args.mutation_check:
        for defect in CLAIMS:
            caught = any(
                act != model(c, term, defect=defect)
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
