#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_0052e530: Return next TSList node or head, clamping signed <= 0 to 0.

    cd tools/emu && .venv/bin/python tslist_node_next_or_head.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 0052e530
"""

import argparse
import hashlib
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x0052E530
CALL_LIMIT = 5000

CLAIMS = (
    "unsigned_instead_of_signed",
    "no_clamp",
    "wrong_head_offset",
    "wrong_link_field_offset",
    "ignore_list_link_offset",
    "always_return_zero",
)


def s32(v):
    v &= 0xFFFFFFFF
    return v - 0x100000000 if (v & 0x80000000) else v


def model(has_node, link_off, head4, head8, node_prev, node_next, node_alt, defect=None):
    if defect == "always_return_zero":
        return 0
    if has_node:
        if defect == "ignore_list_link_offset":
            raw = node_alt
        elif defect == "wrong_link_field_offset":
            raw = node_prev
        else:
            raw = node_next
    else:
        raw = head4 if defect == "wrong_head_offset" else head8
    raw &= 0xFFFFFFFF
    if defect == "no_clamp":
        return raw
    if defect == "unsigned_instead_of_signed":
        return raw if raw != 0 else 0
    return raw if s32(raw) > 0 else 0


def fixed_cases():
    return [
        (False, 0x10, 0x1111, 0x2222, 0x3333, 0x4444, 0x5555),
        (False, 0x10, 0x1111, 0x80000001, 0x3333, 0x4444, 0x5555),
        (False, 0x10, 0x1111, 0, 0x3333, 0x4444, 0x5555),
        (True, 0x10, 0x1111, 0x2222, 0x3333, 0x4444, 0x5555),
        (True, 0x10, 0x1111, 0x2222, 0x3333, 0xFFFFFFFF, 0x5555),
        (True, 0x10, 0x1111, 0x2222, 0x3333, 0, 0x5555),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    out = list(fixed_cases())
    for _ in range(count):
        out.append((
            rng.choice((False, True)),
            rng.choice((0x08, 0x10, 0x18)),
            rng.getrandbits(32),
            rng.choice((0, 1, 0x7FFFFFFF, 0x80000000, 0xFFFFFFFF, rng.getrandbits(32))),
            rng.getrandbits(32),
            rng.choice((0, 1, 0x7FFFFFFF, 0x80000000, 0xFFFFFFFF, rng.getrandbits(32))),
            rng.getrandbits(32),
        ))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x52E530)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    lst = machine.alloc(0x20)
    node = machine.alloc(0x40)
    lst_view = machine.view("ts_list", lst)

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for has_node, link_off, head4, head8, node_prev, node_next, node_alt in cases:
        lst_view.link_offset = link_off
        lst_view.head_prev = head4
        lst_view.head_next = head8
        machine.w32(node + 4, node_alt)
        node_link = machine.view("tslist_link", node + link_off)
        node_link.prev = node_prev
        node_link.next = node_next
        eax = machine.call(FUNC, (node if has_node else 0), ecx=lst, limit=CALL_LIMIT)
        actuals.append(eax & 0xFFFFFFFF)

    for idx, (c, act) in enumerate(zip(cases, actuals, strict=True)):
        exp = model(*c)
        assert act == exp, f"case {idx} mismatch: actual={act:#x} expected={exp:#x}"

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
