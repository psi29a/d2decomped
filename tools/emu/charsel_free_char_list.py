#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_00437b90: Free character-select list at DAT_00779de8 and tail-call FUN_00430a20.

    cd tools/emu && .venv/bin/python charsel_free_char_list.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 00437b90
"""

import argparse
import hashlib
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x00437B90
G_HEAD = 0x00779DE8
FN_FREE = 0x00412650
FN_TAIL = 0x00430A20
STR_FILE = 0x006D4DBC
CALL_LIMIT = 40000

CLAIMS = (
    "skip_free_sub",
    "skip_free_node",
    "swap_free_order",
    "dont_clear_head",
    "skip_tail_call",
    "stop_after_first_node",
)


def fixed_cases():
    return [
        (),
        (0x1001,),
        (0x1001, 0x1002),
        (0x1001, 0x1002, 0x1003),
        (0, 0x2002, 0x3003, 0x4004),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    return [
        tuple(rng.getrandbits(32) for _ in range(rng.randint(0, 6)))
        for _ in range(count)
    ]


def model(subs, node_addrs, defect=None):
    events = []
    items = list(zip(node_addrs, subs, strict=True))
    if defect == "stop_after_first_node":
        items = items[:1]
    for naddr, sub in items:
        e_sub = ("free", sub & 0xFFFFFFFF, STR_FILE, 0x10C, 0)
        e_node = ("free", naddr, STR_FILE, 0x10D, 0)
        if defect == "swap_free_order":
            events.extend((e_node, e_sub))
        else:
            if defect != "skip_free_sub":
                events.append(e_sub)
            if defect != "skip_free_node":
                events.append(e_node)
    if defect != "skip_tail_call":
        events.append(("tail",))
    head_after = (node_addrs[0] if node_addrs else 0) if defect == "dont_clear_head" else 0
    return (tuple(events), head_after)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x437B90)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    pool = [machine.alloc(0x20) for _ in range(8)]
    events = []

    def h_free(e):
        events.append(("free", e.arg(0), e.arg(1), e.arg(2), e.arg(3)))
        return 0

    def h_tail(e):
        events.append(("tail",))
        return 0

    machine.hook(FN_FREE, h_free, 4)
    machine.hook(FN_TAIL, h_tail, 0)

    cases = fixed_cases() + gen_cases(args.count, args.seed)
    actuals = []
    addrs_list = []
    for subs in cases:
        events.clear()
        naddrs = pool[: len(subs)]
        addrs_list.append(naddrs)
        for i, (na, sub) in enumerate(zip(naddrs, subs, strict=True)):
            machine.w32(na + 4, sub)
            machine.w32(na + 0xC, naddrs[i + 1] if i + 1 < len(naddrs) else 0)
        machine.w32(G_HEAD, naddrs[0] if naddrs else 0)
        machine.call(FUNC, limit=CALL_LIMIT)
        actuals.append((tuple(events), machine.r32(G_HEAD)))

    for idx, (subs, naddrs, act) in enumerate(zip(cases, addrs_list, actuals, strict=True)):
        exp = model(subs, naddrs)
        assert act == exp, f"case {idx} mismatch: actual={act} expected={exp}"

    print(f"OK: {len(cases)} cases")
    if args.mutation_check:
        for defect in CLAIMS:
            caught = any(
                act != model(subs, naddrs, defect=defect)
                for subs, naddrs, act in zip(cases, addrs_list, actuals, strict=True)
            )
            assert caught, f"mutation not caught: {defect}"
        print(f"MUTATION-CHECK OK: {len(CLAIMS)}/{len(CLAIMS)} caught")


if __name__ == "__main__":
    main()
