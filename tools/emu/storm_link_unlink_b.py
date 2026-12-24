#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_00418c20: Storm TSLink intrusive list unlink (b).

    cd tools/emu && .venv/bin/python storm_link_unlink_b.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 00418c20
"""

import argparse
import hashlib
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x00418C20
CALL_LIMIT = 20000

CLAIMS = (
    "skip_null_next_guard",
    "skip_inverted_prev_not",
    "wrong_offset_sign",
    "skip_next_prev_update",
    "skip_clear_next",
    "skip_clear_prev",
)


def model(
    has_next,
    is_head_prev,
    offset,
    next_init_prev,
    link_addr,
    next_addr,
    head_slot,
    prev_obj,
    defect=None,
):
    if not has_next:
        if defect == "skip_null_next_guard":
            return (0, 0, next_init_prev, 0)
        return (0, next_init_prev, next_init_prev, 0)

    prev_field = (~head_slot & 0xFFFFFFFF) if is_head_prev else prev_obj
    if is_head_prev:
        target_prev_next = (
            prev_field if defect == "skip_inverted_prev_not" else (~prev_field & 0xFFFFFFFF)
        )
        wrote = next_addr if target_prev_next == head_slot else 0
    else:
        this_obj = (link_addr - offset) & 0xFFFFFFFF
        if defect == "wrong_offset_sign":
            target = (prev_obj - offset) & 0xFFFFFFFF
        else:
            target = (prev_obj + (link_addr - this_obj)) & 0xFFFFFFFF
        wrote = next_addr if target == ((prev_obj + offset) & 0xFFFFFFFF) else 0

    new_next_prev = next_init_prev if defect == "skip_next_prev_update" else prev_field
    new_link_next = next_addr if defect == "skip_clear_next" else 0
    new_link_prev = prev_field if defect == "skip_clear_prev" else 0
    return (new_link_next, new_link_prev, new_next_prev, wrote)


def fixed_cases():
    return [
        (False, True, 0, 0x11223344),
        (True, True, 0, 0x55667788),
        (True, False, 0x0, 0x0),
        (True, False, 0x10, 0x0),
        (True, False, 0x24, 0x0),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    for _ in range(count):
        cases.append((
            rng.choice((False, True, True)),
            rng.choice((True, False)),
            rng.choice((0x0, 0x8, 0x10, 0x18, 0x20, 0x28)),
            rng.getrandbits(32),
        ))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x00418C20)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    this_base = machine.alloc(0x80)
    prev_obj = machine.alloc(0x80)
    next_link = machine.alloc(0x40)
    head_slot = machine.alloc(0x10)

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for has_next, is_head_prev, offset, rand_prev in cases:
        link_addr = this_base + offset
        machine.w32(head_slot, 0)
        machine.w32(prev_obj + offset, 0)
        if not has_next:
            machine.w32(link_addr, 0)
            machine.w32(link_addr + 4, rand_prev)
            machine.w32(next_link + 4, rand_prev)
        else:
            prev_field = (~head_slot & 0xFFFFFFFF) if is_head_prev else prev_obj
            machine.w32(link_addr, next_link)
            machine.w32(link_addr + 4, prev_field)
            machine.w32(next_link + 4, rand_prev if is_head_prev else this_base)
        machine.call(FUNC, 0, ecx=link_addr, limit=CALL_LIMIT)
        actuals.append((
            machine.r32(link_addr),
            machine.r32(link_addr + 4),
            machine.r32(next_link + 4),
            machine.r32(head_slot) if is_head_prev else machine.r32(prev_obj + offset),
        ))

    for idx, (c, act) in enumerate(zip(cases, actuals, strict=True)):
        has_next, is_head_prev, offset, rand_prev = c
        link_addr = this_base + offset
        next_init_prev = rand_prev if (not has_next or is_head_prev) else this_base
        exp = model(
            has_next, is_head_prev, offset, next_init_prev,
            link_addr, next_link, head_slot, prev_obj,
        )
        assert act == exp, f"case {idx} mismatch: actual={act} expected={exp}"

    if args.mutation_check:
        for defect in CLAIMS:
            caught = any(
                act != model(
                    c[0], c[1], c[2],
                    c[3] if (not c[0] or c[1]) else this_base,
                    this_base + c[2], next_link, head_slot, prev_obj,
                    defect=defect,
                )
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
