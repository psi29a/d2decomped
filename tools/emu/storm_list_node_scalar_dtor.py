#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_00419000: Storm intrusive list node scalar deleting destructor.

    cd tools/emu && .venv/bin/python storm_list_node_scalar_dtor.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 00419000
"""

import argparse
import hashlib
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x00419000
FN_FREE = 0x00412650
STR_DELETE = 0x006CC824
CALL_LIMIT = 20000

CLAIMS = (
    "skip_unlink",
    "wrong_neg_prev_not",
    "dont_zero_node_links",
    "invert_delete_flag",
    "wrong_return_zero",
    "always_call_free",
)


def fixed_cases():
    # (linked, neg_prev, flags)
    return [
        (False, False, 0),
        (False, False, 1),
        (True, True, 0),
        (True, True, 1),
        (True, False, 0),
        (True, False, 3),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    return [
        (rng.choice((False, True, True)), rng.choice((False, True)), rng.choice((0, 1, 2, 3)))
        for _ in range(count)
    ]


def model(linked, neg_prev, flags, node, defect=None):
    ret_ok = defect != "wrong_return_zero"
    if linked:
        if defect == "skip_unlink":
            prev_updated = False
            next_prev_ok = False
            zeroed = False
        else:
            prev_updated = not (neg_prev and defect == "wrong_neg_prev_not")
            next_prev_ok = True
            zeroed = defect != "dont_zero_node_links"
    else:
        prev_updated = False
        next_prev_ok = False
        zeroed = True
    free_call = (node, STR_DELETE, 0xFFFFFFFF, 0)
    if defect == "always_call_free":
        freed = (free_call,)
    elif defect == "invert_delete_flag":
        freed = (free_call,) if (flags & 1) == 0 else ()
    else:
        freed = (free_call,) if (flags & 1) != 0 else ()
    return (ret_ok, prev_updated, next_prev_ok, zeroed, freed)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x419000)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    head_slot = machine.alloc(0x10)
    prev_node = machine.alloc(0x10)
    node = machine.alloc(0x10)
    next_node = machine.alloc(0x10)
    head_link = machine.view("storm_list_node", head_slot)
    prev_link = machine.view("storm_list_node", prev_node)
    link = machine.view("storm_list_node", node)
    next_link = machine.view("storm_list_node", next_node)
    frees = []

    def h_free(e):
        frees.append((e.arg(0), e.arg(1), e.arg(2), e.arg(3)))
        return 0

    machine.hook(FN_FREE, h_free, 4)

    cases = fixed_cases() + gen_cases(args.count, args.seed)
    actuals = []
    for linked, neg_prev, flags in cases:
        frees.clear()
        head_link.next = 0xAAAA
        prev_link.next = 0xBBBB
        next_link.next = 0
        if linked:
            link.next = next_node
            if neg_prev:
                prev_val = (~head_slot) & 0xFFFFFFFF
                link.prev = prev_val
                next_link.prev = node
                target_link = head_link
            else:
                prev_val = prev_node
                link.prev = prev_val
                next_link.prev = node
                target_link = prev_link
        else:
            prev_val = 0
            target_link = head_link
            link.next = 0
            link.prev = 0
        eax = machine.call(FUNC, flags, ecx=node, limit=CALL_LIMIT)
        prev_updated = target_link.next == next_node if linked else False
        next_prev_ok = next_link.prev == prev_val if linked else False
        zeroed = link.next == 0 and link.prev == 0
        freed = tuple(frees)
        actuals.append((eax == node, prev_updated, next_prev_ok, zeroed, freed))

    for idx, (c, act) in enumerate(zip(cases, actuals, strict=True)):
        exp = model(*c, node)
        assert act == exp, f"case {idx} mismatch: actual={act} expected={exp}"

    print(f"OK: {len(cases)} cases")
    if args.mutation_check:
        for defect in CLAIMS:
            caught = any(
                act != model(*c, node, defect=defect)
                for c, act in zip(cases, actuals, strict=True)
            )
            assert caught, f"mutation not caught: {defect}"
        print(f"MUTATION-CHECK OK: {len(CLAIMS)}/{len(CLAIMS)} caught")


if __name__ == "__main__":
    main()
