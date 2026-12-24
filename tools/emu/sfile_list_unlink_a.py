#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_00418560: Unlink a node (or list head when node == 0) from a Storm intrusive list.

    cd tools/emu && .venv/bin/python sfile_list_unlink_a.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 00418560
"""

import argparse
import hashlib
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x00418560
CALL_LIMIT = 20000

CLAIMS = (
    "no_null_fallback",
    "skip_zero_next_guard",
    "no_invert_negative_prev",
    "wrong_prev_slot_offset",
    "skip_next_prev_update",
    "skip_clear_node_links",
)


def model(use_node, linked, is_head, link_off, init_prev_slot, init_next_prev, defect=None):
    if not use_node and defect == "no_null_fallback":
        return (init_prev_slot, init_next_prev, 1 if linked else 0, 1 if linked else 0)
    if not linked:
        if defect == "skip_zero_next_guard":
            return (0, 0, 0, 0)
        return (init_prev_slot, init_next_prev, 0, 0x12345678)

    if is_head and defect == "no_invert_negative_prev":
        out_prev_slot = init_prev_slot
    elif (not is_head) and link_off != 0 and defect == "wrong_prev_slot_offset":
        out_prev_slot = init_prev_slot
    else:
        out_prev_slot = "NEXT"

    out_next_prev = init_next_prev if defect == "skip_next_prev_update" else "PREV"
    if defect == "skip_clear_node_links":
        out_n0, out_n4 = "NEXT", "PREV"
    else:
        out_n0, out_n4 = 0, 0
    return (out_prev_slot, out_next_prev, out_n0, out_n4)


def fixed_cases():
    return [
        (True, False, False, 0, 0xAAAA0001),
        (True, True, True, 0, 0xAAAA0002),
        (True, True, False, 0, 0xAAAA0003),
        (True, True, False, 8, 0xAAAA0004),
        (False, True, True, 0, 0xAAAA0005),
        (False, True, False, 8, 0xAAAA0006),
        (False, False, False, 0, 0xAAAA0007),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    for _ in range(count):
        use_node = rng.choice((True, False))
        linked = rng.choice((True, True, False))
        is_head = rng.choice((True, False))
        link_off = rng.choice((0, 4, 8, 12))
        cases.append((use_node, linked, is_head, link_off, rng.getrandbits(32)))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x418560)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    list_buf = machine.alloc(0x40)
    node_buf = machine.alloc(0x40)
    prev_buf = machine.alloc(0x40)
    next_buf = machine.alloc(0x40)

    cases = gen_cases(args.count, args.seed)
    actuals = []
    model_inputs = []
    for use_node, linked, is_head, link_off, init_val in cases:
        target = node_buf if use_node else (list_buf + 4)
        prev_slot = prev_buf if is_head else (prev_buf + link_off)
        prev_val = (~prev_slot) & 0xFFFFFFFF if is_head else prev_buf
        next_prev_init = (target - link_off) & 0xFFFFFFFF

        machine.w32(prev_slot, init_val & 0xFFFFFFFF)
        machine.w32(next_buf + 4, next_prev_init)
        if linked:
            machine.w32(target + 0, next_buf)
            machine.w32(target + 4, prev_val)
        else:
            machine.w32(target + 0, 0)
            machine.w32(target + 4, 0x12345678)

        machine.call(FUNC, node_buf if use_node else 0, ecx=list_buf, limit=CALL_LIMIT)

        got_ps = machine.r32(prev_slot)
        got_np = machine.r32(next_buf + 4)
        got_n0 = machine.r32(target + 0)
        got_n4 = machine.r32(target + 4)

        def tag(v, _next=next_buf, _prev=prev_val):
            if v == _next:
                return "NEXT"
            if v == _prev:
                return "PREV"
            return v

        actuals.append((tag(got_ps), tag(got_np), tag(got_n0), tag(got_n4)))
        model_inputs.append((use_node, linked, is_head, link_off, init_val & 0xFFFFFFFF, next_prev_init))

    for idx, (inp, act) in enumerate(zip(model_inputs, actuals, strict=True)):
        exp = model(*inp)
        assert act == exp, f"case {idx} mismatch: actual={act} expected={exp}"

    if args.mutation_check:
        for defect in CLAIMS:
            caught = any(
                act != model(*inp, defect=defect)
                for inp, act in zip(model_inputs, actuals, strict=True)
            )
            assert caught, f"mutation not caught: {defect}"

    print(
        f"OK: {len(cases)} cases, {len(CLAIMS)} mutations"
        if args.mutation_check
        else f"OK: {len(cases)} cases"
    )


if __name__ == "__main__":
    main()
