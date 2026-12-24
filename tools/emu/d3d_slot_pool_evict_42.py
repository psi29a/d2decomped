#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_006bb390: Evict one D3D floor cache slot, clear owner u16 at +0x42, append to free list.

    cd tools/emu && .venv/bin/python d3d_slot_pool_evict_42.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 006bb390
"""

import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x006BB390
PICK_VICTIM = 0x006BB1F0
CALL_LIMIT = 20000

CLAIMS = (
    "run_when_count_zero",
    "skip_clear_owner_word_42",
    "skip_clear_node_owner",
    "no_dec_when_node_null",
    "skip_link_tail_next",
    "skip_update_pool_tail",
)


def model(count, has_node, has_owner, has_head, owner_word, node_ptr, tail_ptr, defect=None):
    called = False
    out_count = count
    out_owner_word = owner_word
    out_node_owner = 1 if has_owner else 0
    out_head = tail_ptr if has_head else 0
    out_tail = tail_ptr if has_head else 0
    out_tail_next = 0
    out_node_prev = 0

    if count == 0 and defect != "run_when_count_zero":
        return (called, out_count, out_owner_word, out_node_owner, out_head, out_tail, out_tail_next, out_node_prev)

    called = True
    if not has_node:
        if defect != "no_dec_when_node_null":
            out_count = (out_count - 1) & 0xFFFFFFFF
        return (called, out_count, out_owner_word, out_node_owner, out_head, out_tail, out_tail_next, out_node_prev)

    if has_owner:
        if defect != "skip_clear_owner_word_42":
            out_owner_word = 0
        if defect != "skip_clear_node_owner":
            out_node_owner = 0

    if not has_head:
        out_head = node_ptr
        if defect != "skip_update_pool_tail":
            out_tail = node_ptr
    else:
        if defect != "skip_link_tail_next":
            out_tail_next = node_ptr
        out_node_prev = tail_ptr
        if defect != "skip_update_pool_tail":
            out_tail = node_ptr

    out_count = (out_count - 1) & 0xFFFFFFFF
    return (called, out_count, out_owner_word, out_node_owner, out_head, out_tail, out_tail_next, out_node_prev)


def fixed_cases(node_ptr, tail_ptr):
    return [
        (0, True, True, False, 0x1234, node_ptr, tail_ptr),
        (3, False, True, False, 0x1234, node_ptr, tail_ptr),
        (3, True, False, False, 0x1234, node_ptr, tail_ptr),
        (3, True, True, False, 0x5678, node_ptr, tail_ptr),
        (3, True, True, True, 0x9ABC, node_ptr, tail_ptr),
        (1, True, False, True, 0x4321, node_ptr, tail_ptr),
    ]


def gen_cases(count, seed, node_ptr, tail_ptr):
    rng = random.Random(seed)
    cases = list(fixed_cases(node_ptr, tail_ptr))
    for _ in range(count):
        cnt = rng.choice((0, 1, 2, 10, 50))
        has_node = rng.choice((True, True, False))
        has_owner = rng.choice((True, False))
        has_head = rng.choice((True, False))
        owner_word = rng.randint(1, 0xFFFF)
        cases.append((cnt, has_node, has_owner, has_head, owner_word, node_ptr, tail_ptr))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x6BB390)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    pool = machine.alloc(0x20)
    node = machine.alloc(0x20)
    tail = machine.alloc(0x20)
    owner = machine.alloc(0x60)
    state = {"ret": 0, "called": False}

    def hook_pick(e):
        assert e.mu.reg_read(UC_X86_REG_ECX) == pool
        state["called"] = True
        return state["ret"]

    machine.hook(PICK_VICTIM, hook_pick, 0)

    cases = gen_cases(args.count, args.seed, node, tail)
    actuals = []
    for cnt, has_node, has_owner, has_head, owner_word, _n, _t in cases:
        state["ret"] = node if has_node else 0
        state["called"] = False
        machine.w32(pool + 0x04, cnt)
        machine.w32(pool + 0x10, tail if has_head else 0)
        machine.w32(pool + 0x14, tail if has_head else 0)
        machine.w32(tail + 0x10, 0)
        machine.w32(node + 0x04, owner if has_owner else 0)
        machine.w32(node + 0x14, 0)
        machine.w32(owner + 0x42, owner_word)
        machine.call(FUNC, ecx=pool, limit=CALL_LIMIT)
        actuals.append((
            state["called"],
            machine.r32(pool + 0x04),
            machine.r16(owner + 0x42),
            1 if machine.r32(node + 0x04) != 0 else 0,
            machine.r32(pool + 0x10),
            machine.r32(pool + 0x14),
            machine.r32(tail + 0x10),
            machine.r32(node + 0x14),
        ))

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
