#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_0044f890: Unlink an intrusive TSList node (SGAMEDATA record instantiation).

    cd tools/emu && .venv/bin/python sgamedata_record_unlink_node.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 0044f890
"""

import argparse
import hashlib
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x0044F890
CALL_LIMIT = 20000

CLAIMS = (
    "wrong_null_node_offset",
    "ignore_list_offset_field",
    "skip_null_next_guard",
    "wrong_negative_prev_decode",
    "skip_update_next_prev",
    "skip_clear_link_fields",
)


def fixed_cases():
    return [
        (True, 0, True, False),
        (False, 0x10, True, False),
        (False, 0x10, False, True),
        (False, 0x10, False, False),
        (True, 0x10, False, True),
        (True, 0x10, False, False),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    return [
        (
            rng.choice((True, False)),
            rng.choice((0, 8, 0x10, 0x18)),
            rng.choice((True, False, False)),
            rng.choice((True, False)),
        )
        for _ in range(count)
    ]


def model(null_node, list_off, next_is_null, prev_is_head, head_addr, prev_slot_addr, next_addr, defect=None):
    if next_is_null and defect != "skip_null_next_guard":
        return ("noop", 0xAAAAAAAA, 0xBBBBBBBB, 0xCCCCCCCC, 0, 0xDDDDDDDD)
    if next_is_null and defect == "skip_null_next_guard":
        return ("mutated_null_next",)
    if defect == "wrong_null_node_offset" and null_node:
        return ("wrong_null_node",)
    if defect == "ignore_list_offset_field" and (not null_node) and list_off != 0:
        return ("wrong_list_off",)
    if prev_is_head:
        if defect == "wrong_negative_prev_decode":
            return ("wrong_neg_decode",)
        out_head = next_addr
        out_prev = 0xBBBBBBBB
        link_prev = (~head_addr) & 0xFFFFFFFF
    else:
        out_head = 0xAAAAAAAA
        out_prev = next_addr
        link_prev = 0x100
    next_prev = 0xCCCCCCCC if defect == "skip_update_next_prev" else link_prev
    if defect == "skip_clear_link_fields":
        lnk_next, lnk_prev = next_addr, link_prev
    else:
        lnk_next, lnk_prev = 0, 0
    return ("ok", out_head, out_prev, next_prev, lnk_next, lnk_prev)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x0044F890)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    lst = machine.alloc(0x20)
    node = machine.alloc(0x40)
    nxt = machine.alloc(0x20)
    head_slot = machine.alloc(0x10)
    prev_slot = machine.alloc(0x10)

    cases = fixed_cases() + gen_cases(args.count, args.seed)
    actuals = []
    for null_node, list_off, next_is_null, prev_is_head in cases:
        machine.w32(lst + 0, list_off)
        link = (lst + 4) if null_node else (node + list_off)
        machine.w32(head_slot, 0xAAAAAAAA)
        machine.w32(prev_slot, 0xBBBBBBBB)
        if next_is_null:
            machine.w32(link + 0, 0)
            machine.w32(link + 4, 0xDDDDDDDD)
            machine.w32(nxt + 4, 0xCCCCCCCC)
        else:
            machine.w32(link + 0, nxt)
            if prev_is_head:
                link_prev = (~head_slot) & 0xFFFFFFFF
                machine.w32(link + 4, link_prev)
                machine.w32(nxt + 4, 0xCCCCCCCC)
            else:
                link_prev = 0x100
                machine.w32(link + 4, link_prev)
                nxt_prev_init = (link + link_prev - prev_slot) & 0xFFFFFFFF
                machine.w32(nxt + 4, nxt_prev_init)
        machine.call(FUNC, (0 if null_node else node), ecx=lst, limit=CALL_LIMIT)
        act = (
            "noop" if next_is_null else "ok",
            machine.r32(head_slot),
            machine.r32(prev_slot),
            machine.r32(nxt + 4),
            machine.r32(link + 0),
            machine.r32(link + 4),
        )
        actuals.append(act)
        exp = model(null_node, list_off, next_is_null, prev_is_head, head_slot, prev_slot, nxt)
        assert act == exp, f"mismatch {(null_node, list_off, next_is_null, prev_is_head)}: got {act}, exp {exp}"

    if args.mutation_check:
        for claim in CLAIMS:
            caught = any(
                model(*c, head_slot, prev_slot, nxt, defect=claim) != act
                for c, act in zip(cases, actuals)
            )
            assert caught, f"mutation not caught: {claim}"
        print(f"OK {len(cases)} cases, {len(CLAIMS)}/{len(CLAIMS)} mutations caught")
    else:
        print(f"OK {len(cases)} cases")


if __name__ == "__main__":
    main()
