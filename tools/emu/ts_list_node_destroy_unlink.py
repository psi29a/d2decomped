#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_0044fbe0: Call FUN_0044f8e0(this) then unlink intrusive TSLink at +4.

    cd tools/emu && .venv/bin/python ts_list_node_destroy_unlink.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 0044fbe0
"""

import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x0044FBE0
DTOR_BODY = 0x0044F8E0
CALL_LIMIT = 20000

CLAIMS = (
    "skip_dtor_call",
    "skip_null_next_check",
    "wrong_neg_prev_not",
    "skip_next_prev_update",
    "skip_clear_node_links",
    "drop_delta_in_pos_prev",
)


def model(mode, delta, defect=None):
    events = [] if defect == "skip_dtor_call" else [("dtor",)]
    if mode == "unlinked":
        if defect == "skip_null_next_check":
            return (tuple(events), 1, 0, 0, 0)
        return (tuple(events), 0xAAAAAAAA, 0xBBBBBBBB, 0, 0xCCCCCCCC)
    if mode == "head":
        target_written = 0xAAAAAAAA if defect == "wrong_neg_prev_not" else 1
        next_prev_ok = False if defect == "skip_next_prev_update" else True
        cleared = False if defect == "skip_clear_node_links" else True
        return (tuple(events), target_written, 1 if next_prev_ok else 0, 0 if cleared else 1, 0 if cleared else 1)
    # middle node with optional delta = eax - [next+4]
    use_delta = 0 if defect == "drop_delta_in_pos_prev" else delta
    next_prev_ok = False if defect == "skip_next_prev_update" else True
    cleared = False if defect == "skip_clear_node_links" else True
    return (tuple(events), use_delta, 1 if next_prev_ok else 0, 0 if cleared else 1, 0 if cleared else 1)


def fixed_cases():
    return [
        ("unlinked", 0),
        ("head", 0),
        ("middle", 0),
        ("middle", 4),
        ("middle", 8),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    for _ in range(count):
        mode = rng.choice(("unlinked", "head", "middle"))
        delta = rng.choice((0, 4, 8)) if mode == "middle" else 0
        cases.append((mode, delta))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x44FBE0)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    slab = machine.alloc(0x100)
    head_slot = slab + 0x00
    prev_base = slab + 0x10
    obj = slab + 0x40
    link = obj + 4
    nxt = slab + 0x80
    state = {"events": []}

    def on_dtor(e):
        assert e.mu.reg_read(UC_X86_REG_ECX) == obj
        state["events"].append(("dtor",))
        return 0

    machine.hook(DTOR_BODY, on_dtor, 0)

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for mode, delta in cases:
        state["events"].clear()
        machine.w32(head_slot, 0xAAAAAAAA)
        for off in (0, 4, 8):
            machine.w32(prev_base + off, 0xAAAAAAAA)
        machine.w32(nxt + 4, 0xBBBBBBBB)

        if mode == "unlinked":
            machine.w32(link, 0)
            machine.w32(link + 4, 0xCCCCCCCC)
            machine.call(FUNC, ecx=obj, limit=CALL_LIMIT)
            actuals.append((
                tuple(state["events"]),
                machine.r32(head_slot),
                machine.r32(nxt + 4),
                machine.r32(link),
                machine.r32(link + 4),
            ))
        elif mode == "head":
            prev_val = (~head_slot) & 0xFFFFFFFF
            machine.w32(link, nxt)
            machine.w32(link + 4, prev_val)
            machine.w32(nxt + 4, link)
            machine.call(FUNC, ecx=obj, limit=CALL_LIMIT)
            actuals.append((
                tuple(state["events"]),
                1 if machine.r32(head_slot) == nxt else machine.r32(head_slot),
                1 if machine.r32(nxt + 4) == prev_val else 0,
                0 if machine.r32(link) == 0 else 1,
                0 if machine.r32(link + 4) == 0 else 1,
            ))
        else:
            machine.w32(link, nxt)
            machine.w32(link + 4, prev_base)
            machine.w32(nxt + 4, (link - delta) & 0xFFFFFFFF)
            machine.call(FUNC, ecx=obj, limit=CALL_LIMIT)
            written_off = -1
            for off in (0, 4, 8):
                if machine.r32(prev_base + off) == nxt:
                    written_off = off
            actuals.append((
                tuple(state["events"]),
                written_off,
                1 if machine.r32(nxt + 4) == prev_base else 0,
                0 if machine.r32(link) == 0 else 1,
                0 if machine.r32(link + 4) == 0 else 1,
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
