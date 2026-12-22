#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_0041f460: Storm TSList destructor — clear list via slist_clear_3 and unlink head.

    cd tools/emu && .venv/bin/python storm_slist_destroy_3.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 0041f460
"""

import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x0041F460
CLEAR_FN = 0x0041EE40
CALL_LIMIT = 20000

CLAIMS = (
    "skip_clear_call",
    "skip_null_next_guard",
    "wrong_sentinel_decode",
    "wrong_nonneg_offset",
    "skip_next_prev_update",
    "skip_zero_link",
)


def fixed_cases():
    return [
        ("null_next", 0, 0x12345678),
        ("sentinel", 0, 0),
        ("node_off8", 8, 0),
        ("node_off4", 4, 0),
        ("node_off0", 0, 0),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    out = []
    for _ in range(count):
        kind = rng.choice(("null_next", "sentinel", "node_off8", "node_off4", "node_off0"))
        off = {"node_off8": 8, "node_off4": 4}.get(kind, 0)
        extra = rng.getrandbits(32)
        out.append((kind, off, extra))
    return out


def model(kind, off, extra, head_addr, prev_buf, next_node, defect=None):
    cleared = defect != "skip_clear_call"
    head_val = 0xDEADBEEF
    prev_slots = [0x11111111, 0x22222222, 0x33333333]
    next_prev_init = 0x44444444

    if kind == "null_next":
        link_next = 0
        link_prev = 0 if defect == "skip_null_next_guard" else (extra & 0xFFFFFFFF)
        return (cleared, link_next, link_prev, head_val, tuple(prev_slots), next_prev_init)

    if kind == "sentinel":
        prev_val = (~head_addr) & 0xFFFFFFFF
        if defect != "wrong_sentinel_decode":
            head_val = next_node
    else:
        prev_val = prev_buf
        slot_idx = 0 if defect == "wrong_nonneg_offset" else (off // 4)
        prev_slots[slot_idx] = next_node

    next_prev_out = next_prev_init if defect == "skip_next_prev_update" else prev_val
    if defect == "skip_zero_link":
        link_next, link_prev = next_node, prev_val
    else:
        link_next, link_prev = 0, 0
    return (cleared, link_next, link_prev, head_val, tuple(prev_slots), next_prev_out)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x0041F460)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    lst = machine.alloc(0x20)
    head_slot = machine.alloc(0x10)
    prev_buf = machine.alloc(0x20)
    next_node = machine.alloc(0x20)
    link_addr = lst + 4

    state = {"cleared": False}

    def on_clear(e):
        if e.mu.reg_read(UC_X86_REG_ECX) == lst:
            state["cleared"] = True
        return 0

    machine.hook(CLEAR_FN, on_clear, 0)

    cases = fixed_cases() + gen_cases(args.count, args.seed)
    actuals = []
    for kind, off, extra in cases:
        machine.w32(head_slot, 0xDEADBEEF)
        machine.w32(prev_buf + 0, 0x11111111)
        machine.w32(prev_buf + 4, 0x22222222)
        machine.w32(prev_buf + 8, 0x33333333)
        if kind == "null_next":
            machine.w32(link_addr + 0, 0)
            machine.w32(link_addr + 4, extra)
            machine.w32(next_node + 4, 0x44444444)
        elif kind == "sentinel":
            machine.w32(link_addr + 0, next_node)
            machine.w32(link_addr + 4, (~head_slot) & 0xFFFFFFFF)
            machine.w32(next_node + 4, 0x44444444)
        else:
            machine.w32(link_addr + 0, next_node)
            machine.w32(link_addr + 4, prev_buf)
            machine.w32(next_node + 4, (link_addr - off) & 0xFFFFFFFF)
        state["cleared"] = False
        machine.call(FUNC, ecx=lst, limit=CALL_LIMIT)
        actuals.append((
            state["cleared"],
            machine.r32(link_addr + 0),
            machine.r32(link_addr + 4),
            machine.r32(head_slot),
            (machine.r32(prev_buf), machine.r32(prev_buf + 4), machine.r32(prev_buf + 8)),
            machine.r32(next_node + 4),
        ))

    for idx, (c, act) in enumerate(zip(cases, actuals, strict=True)):
        exp = model(*c, head_slot, prev_buf, next_node)
        assert act == exp, f"case {idx} mismatch: actual={act} expected={exp}"

    if args.mutation_check:
        for defect in CLAIMS:
            caught = any(
                act != model(*c, head_slot, prev_buf, next_node, defect=defect)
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
