#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_00417e90: Pure leaf Storm intrusive TSLink node unlink helper.

    cd tools/emu && .venv/bin/python storm_list_node_unlink.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 00417e90
"""

import argparse
import hashlib
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x00417E90
CALL_LIMIT = 20000

CLAIMS = (
    "skip_default_owner_plus_4",
    "skip_null_prevlink_guard",
    "neg_instead_of_not_sentinel",
    "skip_update_prev_next",
    "skip_zero_node_prevlink",
    "skip_zero_node_next",
)


def model(use_arg, linked, is_last, link_off, defect=None):
    # Returns (node_p0, node_p4, pred_next, succ_prev) in symbolic form
    if not use_arg and defect == "skip_default_owner_plus_4":
        return ("orig", "orig", "orig", "orig")
    if not linked:
        if defect == "skip_null_prevlink_guard":
            return (0, 0, "updated", "updated")
        return (0, "orig", "orig", "orig")

    succ_prev = "neg_err" if (is_last and defect == "neg_instead_of_not_sentinel") else "pred"
    pred_next = "orig" if defect == "skip_update_prev_next" else ("sentinel" if is_last else "succ")
    node_p0 = "pred" if defect == "skip_zero_node_prevlink" else 0
    node_p4 = ("sentinel" if is_last else "succ") if defect == "skip_zero_node_next" else 0
    return (node_p0, node_p4, pred_next, succ_prev)


def fixed_cases():
    return [
        (True, False, False, 0x10),
        (False, True, True, 0x10),
        (True, True, False, 0x18),
        (True, True, True, 0x08),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    for _ in range(count):
        cases.append((
            rng.choice((False, True)),
            rng.choice((False, True, True)),
            rng.choice((False, True)),
            rng.choice((0, 4, 8, 16, 24)),
        ))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x417E90)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    owner = machine.alloc(0x80)
    pred = machine.alloc(0x80)
    item = machine.alloc(0x80)
    succ_obj = machine.alloc(0x80)

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for use_arg, linked, is_last, link_off in cases:
        node = (item + link_off) if use_arg else (owner + 4)
        obj_base = item if use_arg else (owner + 4 - link_off)
        succ_link = succ_obj + link_off
        sentinel = (~pred) & 0xFFFFFFFF

        # Setup pred (a Storm link at pred: +0 prevlink, +4 next object)
        pred_view = machine.view("storm_link", pred)
        pred_view.prevlink = 0x11111111
        pred_view.next = obj_base & 0xFFFFFFFF
        # Setup succ_link
        succ_view = machine.view("storm_link", succ_link)
        succ_view.prevlink = node
        succ_view.next = 0x22222222
        # Setup node
        node_view = machine.view("storm_link", node)
        if linked:
            node_view.prevlink = pred
            node_view.next = sentinel if is_last else succ_obj
        else:
            node_view.prevlink = 0
            node_view.next = 0x33333333

        machine.call(FUNC, node if use_arg else 0, ecx=owner, limit=CALL_LIMIT)

        got_n0 = node_view.prevlink
        got_n4 = node_view.next
        got_pred_next = pred_view.next
        got_succ_prev = machine.view("storm_link", pred if is_last else succ_link).prevlink

        def sym_n0(v, pred=pred):
            if v == 0:
                return 0
            return "pred" if v == pred else f"0x{v:x}"

        def sym_n4(v, sentinel=sentinel, succ_obj=succ_obj):
            if v == 0:
                return 0
            if v == 0x33333333:
                return "orig"
            if v == sentinel:
                return "sentinel"
            return "succ" if v == succ_obj else f"0x{v:x}"

        def sym_pn(v, obj_base=obj_base, sentinel=sentinel, succ_obj=succ_obj):
            if v == (obj_base & 0xFFFFFFFF):
                return "orig"
            if v == sentinel:
                return "sentinel"
            return "succ" if v == succ_obj else f"0x{v:x}"

        def sym_sp(v, pred=pred, node=node):
            if v == pred:
                return "pred"
            if v in (0x11111111, node):
                return "orig"
            return f"0x{v:x}"

        actuals.append((sym_n0(got_n0), sym_n4(got_n4), sym_pn(got_pred_next), sym_sp(got_succ_prev)))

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
