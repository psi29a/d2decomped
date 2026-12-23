#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_0044f8e0: Pure leaf Storm TSList drain loop unlinking all items until [ECX+8] <= 0.

    cd tools/emu && .venv/bin/python storm_list_drain_44f8e0.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 0044f8e0
"""

import argparse
import hashlib
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x0044F8E0
CALL_LIMIT = 50000

CLAIMS = (
    "unlink_only_first",
    "stop_before_last",
    "skip_zero_prevlink",
    "skip_zero_next",
    "skip_head_prevlink_reset",
    "skip_head_next_reset",
)


def model(n_items, defect=None):
    if n_items == 0:
        return ("head_sentinel", "head_self", ())
    if defect == "unlink_only_first":
        nodes = tuple((0, 0) if i == 0 else ("linked", "linked") for i in range(n_items))
        h_next = "head_sentinel" if n_items == 1 else "non_empty"
        return (h_next, "head_self", nodes)
    if defect == "stop_before_last":
        nodes = tuple((0, 0) if i < n_items - 1 else ("linked", "linked") for i in range(n_items))
        return ("non_empty", "head_self", nodes)
    nodes = tuple(
        (
            "linked" if defect == "skip_zero_prevlink" else 0,
            "linked" if defect == "skip_zero_next" else 0,
        )
        for _ in range(n_items)
    )
    h_next = "non_empty" if defect == "skip_head_next_reset" else "head_sentinel"
    h_prev = "other" if defect == "skip_head_prevlink_reset" else "head_self"
    return (h_next, h_prev, nodes)


def fixed_cases():
    return [
        (0, 8),
        (1, 0),
        (2, 12),
        (4, 16),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    for _ in range(count):
        cases.append((rng.randint(0, 8), rng.choice((0, 4, 8, 12, 16))))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=30)
    ap.add_argument("--seed", type=int, default=0x0044F8E0)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    head = machine.alloc(0x40)
    items = [machine.alloc(0x40) for _ in range(10)]
    head_link = head + 4
    sentinel = (~head_link) & 0xFFFFFFFF

    head_list = machine.view("storm_list", head)
    head_link_view = machine.view("storm_link", head_link)

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for n_items, link_off in cases:
        head_list.link_offset = link_off
        if n_items == 0:
            head_link_view.prevlink = head_link
            head_link_view.next = sentinel
        else:
            head_link_view.prevlink = items[n_items - 1] + link_off
            head_link_view.next = items[0]
            for i in range(n_items):
                link_view = machine.view("storm_link", items[i] + link_off)
                prev_l = head_link if i == 0 else (items[i - 1] + link_off)
                next_o = sentinel if i == n_items - 1 else items[i + 1]
                link_view.prevlink = prev_l
                link_view.next = next_o

        machine.call(FUNC, ecx=head, limit=CALL_LIMIT)

        h_prev_v = head_link_view.prevlink
        h_next_v = head_link_view.next
        h_next = "head_sentinel" if h_next_v == sentinel else "non_empty"
        h_prev = "head_self" if h_prev_v == head_link else "other"
        nodes = tuple(
            (
                0 if machine.view("storm_link", items[i] + link_off).prevlink == 0 else "linked",
                0 if machine.view("storm_link", items[i] + link_off).next == 0 else "linked",
            )
            for i in range(n_items)
        )
        actuals.append((h_next, h_prev, nodes))

    for idx, ((n_items, _), act) in enumerate(zip(cases, actuals, strict=True)):
        exp = model(n_items)
        assert act == exp, f"case {idx} mismatch: actual={act} expected={exp}"

    if args.mutation_check:
        for defect in CLAIMS:
            caught = any(
                act != model(n_items, defect=defect)
                for (n_items, _), act in zip(cases, actuals, strict=True)
            )
            assert caught, f"mutation not caught: {defect}"

    print(
        f"OK: {len(cases)} cases, {len(CLAIMS)} mutations"
        if args.mutation_check
        else f"OK: {len(cases)} cases"
    )


if __name__ == "__main__":
    main()
