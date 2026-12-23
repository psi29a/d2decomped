#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_0051772a: Unlink a message-source node, release its list state, and free via SMemFree.

    cd tools/emu && .venv/bin/python message_source_unlink_free.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 0051772a
"""

import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x0051772A
UNLINK_NODE = 0x005175CB
NODE_RELEASE = 0x005176B4
SMEM_FREE = 0x00412650
TYPE_TAG = 0x0072F9FC
CALL_LIMIT = 20000

CLAIMS = (
    "skip_unlink_call",
    "skip_release_call",
    "wrong_release_flag",
    "wrong_free_line",
    "wrong_free_tag",
    "return_zero_instead_of_unlink_ret",
)


def model(container, node, unlink_ret, defect=None):
    events = []
    if defect != "skip_unlink_call":
        events.append(("unlink", container & 0xFFFFFFFF, node & 0xFFFFFFFF))
    if defect != "skip_release_call":
        rel_flag = 1 if defect == "wrong_release_flag" else 0
        events.append(("release", node & 0xFFFFFFFF, rel_flag))
    line = 0xFFFFFFFF if defect == "wrong_free_line" else 0xFFFFFFFE
    tag = 0 if defect == "wrong_free_tag" else TYPE_TAG
    events.append(("free", node & 0xFFFFFFFF, tag, line, 0))
    ret = 0 if defect == "return_zero_instead_of_unlink_ret" else (unlink_ret & 0xFFFFFFFF)
    return (ret, tuple(events))


def fixed_cases():
    return [
        (0x10001000, 0x20002000, 0x30003000),
        (0x12345678, 0x87654321, 0),
        (0x00000001, 0x00000002, 1),
        (0xAABBCCDD, 0x55667788, 0xFFFFFFFF),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    for _ in range(count):
        cases.append((rng.getrandbits(32), rng.getrandbits(32), rng.getrandbits(32)))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x51772A)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    state = {"events": [], "unlink_ret": 0}

    def on_unlink(e):
        state["events"].append(("unlink", e.mu.reg_read(UC_X86_REG_ECX), e.arg(0)))
        return state["unlink_ret"]

    def on_release(e):
        state["events"].append(("release", e.mu.reg_read(UC_X86_REG_ECX), e.arg(0)))
        return 0

    def on_free(e):
        state["events"].append(("free", e.arg(0), e.arg(1), e.arg(2), e.arg(3)))
        return 1

    machine.hook(UNLINK_NODE, on_unlink, 1)
    machine.hook(NODE_RELEASE, on_release, 1)
    machine.hook(SMEM_FREE, on_free, 4)

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for container, node, unlink_ret in cases:
        state["events"].clear()
        state["unlink_ret"] = unlink_ret
        ret = machine.call(FUNC, node, ecx=container, limit=CALL_LIMIT) & 0xFFFFFFFF
        actuals.append((ret, tuple(state["events"])))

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
