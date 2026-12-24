#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_0041d110: Remove all Storm handler records matching a key from list 0x708420.

    cd tools/emu && .venv/bin/python handler_list_remove_by_key.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 0041d110
"""

import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x0041D110
LOCK_ACQ = 0x0041C1A0
LOCK_REL = 0x0041C1E0
DEL_REC = 0x0041CA10
LIST_OBJ = 0x00708420
HEAD_ADDR = 0x00708428
CALL_LIMIT = 50000

CLAIMS = (
    "skip_lock_acquire",
    "skip_lock_release",
    "treat_negative_head_as_valid",
    "wrong_key_offset",
    "wrong_list_ecx",
    "stop_after_first_match",
)


def s32(v):
    v &= 0xFFFFFFFF
    return v - 0x100000000 if v >= 0x80000000 else v


def model(head_sentinel, nodes, target_key, node_addrs, defect=None):
    events = []
    if defect != "skip_lock_acquire":
        events.append(("lock",))
    if not nodes:
        if defect == "treat_negative_head_as_valid" and s32(head_sentinel) < 0:
            events.append(("bad_neg_head",))
    else:
        for idx, (key, _next_sentinel) in enumerate(nodes):
            cmp_val = (node_addrs[idx + 1] if idx + 1 < len(nodes) else _next_sentinel) if defect == "wrong_key_offset" else key
            if cmp_val == target_key:
                ecx_val = 0 if defect == "wrong_list_ecx" else LIST_OBJ
                events.append(("del", ecx_val, node_addrs[idx]))
                if defect == "stop_after_first_match":
                    break
    if defect != "skip_lock_release":
        events.append(("unlock",))
    return tuple(events)


def fixed_cases():
    return [
        # negative sentinel head (empty list)
        (0xFFFFFFFF, (), 0x42),
        # zero head (empty list)
        (0, (), 0x42),
        # multiple matches + non-matches
        (0, ((0x42, 0), (0x99, 0), (0x42, 0xFFFFFFFF)), 0x42),
        # no matches
        (0, ((1, 0), (2, 0xFFFFFFFF)), 3),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    for _ in range(count):
        n = rng.randint(0, 5)
        if n == 0:
            cases.append((rng.choice([0, 0xFFFFFFFF, 0x80000000]), (), rng.randint(1, 10)))
        else:
            keys = [rng.randint(1, 4) for _ in range(n)]
            end_sent = rng.choice([0, 0xFFFFFFFF, 0x80000001])
            nodes = tuple((k, end_sent) for k in keys)
            cases.append((0, nodes, rng.randint(1, 4)))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x41D110)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    pool = machine.alloc(0x100)
    node_addrs = [pool + i * 16 for i in range(8)]
    state = {"events": [], "next_map": {}}

    def h_lock(e):
        state["events"].append(("lock",))
        return 0

    def h_unlock(e):
        state["events"].append(("unlock",))
        return 0

    def h_del(e):
        ecx = e.mu.reg_read(UC_X86_REG_ECX)
        rec = e.arg(0)
        state["events"].append(("del", ecx, rec))
        return state["next_map"].get(rec, 0)

    machine.hook(LOCK_ACQ, h_lock, 0)
    machine.hook(LOCK_REL, h_unlock, 0)
    machine.hook(DEL_REC, h_del, 1)

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for head_sent, nodes, target_key in cases:
        state["events"] = []
        state["next_map"] = {}
        if not nodes:
            machine.w32(HEAD_ADDR, head_sent)
        else:
            machine.w32(HEAD_ADDR, node_addrs[0])
            for i, (key, end_sent) in enumerate(nodes):
                nxt = node_addrs[i + 1] if i + 1 < len(nodes) else end_sent
                machine.w32(node_addrs[i] + 0, 0)
                machine.w32(node_addrs[i] + 4, nxt)
                machine.w32(node_addrs[i] + 8, key)
                state["next_map"][node_addrs[i]] = nxt
        machine.call(FUNC, target_key, limit=CALL_LIMIT)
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
