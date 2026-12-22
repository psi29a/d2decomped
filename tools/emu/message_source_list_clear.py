#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_005176f8: Drain and free all TMESSAGESOURCE nodes from container [ECX+8].

    cd tools/emu && .venv/bin/python message_source_list_clear.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 005176f8
"""

import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x005176F8
NODE_RELEASE = 0x005176B4
SMEM_FREE = 0x00412650
TYPE_TAG = 0x0072F9FC
CALL_LIMIT = 40000

CLAIMS = (
    "break_after_one_node",
    "treat_negative_as_nonempty",
    "skip_release_call",
    "wrong_release_flag",
    "wrong_free_tag",
    "wrong_free_line",
)


def model(nodes, sentinel, defect=None):
    events = []
    seq = list(nodes)
    if defect == "treat_negative_as_nonempty" and (sentinel & 0x80000000):
        seq.append(sentinel & 0xFFFFFFFF)
    if defect == "break_after_one_node":
        seq = seq[:1]
    rel_flag = 1 if defect == "wrong_release_flag" else 0
    tag = 0 if defect == "wrong_free_tag" else TYPE_TAG
    line = 0xFFFFFFFF if defect == "wrong_free_line" else 0xFFFFFFFE
    for n in seq:
        if defect != "skip_release_call":
            events.append(("release", n, rel_flag))
        events.append(("free", n, tag, line, 0))
    return tuple(events)


def fixed_cases():
    return [
        ((), 0),
        ((), 0xFFFFFFFF),
        ((0x10001000,), 0),
        ((0x10001000, 0x20002000, 0x30003000), 0xFFFFFFFF),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    for _ in range(count):
        n = rng.randint(0, 5)
        nodes = tuple(rng.randint(1, 0x7FFFFFFF) for _ in range(n))
        sentinel = rng.choice((0, 0xFFFFFFFF, 0x80000000))
        cases.append((nodes, sentinel))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x5176F8)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    container = machine.alloc(0x20)
    state = {"events": [], "queue": [], "sentinel": 0}

    def on_release(e):
        node = e.mu.reg_read(UC_X86_REG_ECX)
        state["events"].append(("release", node, e.arg(0)))
        nxt = state["queue"].pop(0) if state["queue"] else state["sentinel"]
        e.w32(container + 8, nxt)
        return 0

    def on_free(e):
        state["events"].append(("free", e.arg(0), e.arg(1), e.arg(2), e.arg(3)))
        return 1

    machine.hook(NODE_RELEASE, on_release, 1)
    machine.hook(SMEM_FREE, on_free, 4)

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for nodes, sentinel in cases:
        state["events"].clear()
        state["sentinel"] = sentinel
        if nodes:
            machine.w32(container + 8, nodes[0])
            state["queue"] = list(nodes[1:])
        else:
            machine.w32(container + 8, sentinel)
            state["queue"] = []
        machine.call(FUNC, ecx=container, limit=CALL_LIMIT)
        actuals.append(tuple(state["events"]))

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
