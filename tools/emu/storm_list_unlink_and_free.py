#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_0052e600: Read next pointer, unlink, and SMemFree a Storm intrusive list item.

    cd tools/emu && .venv/bin/python storm_list_unlink_and_free.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 0052e600
"""

import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x0052E600
UNLINK_FN = 0x0044F820
SMEM_FREE = 0x00412650
FREE_TAG = 0x0070F56C
FREE_LINE = 0xFFFFFFFE
CALL_LIMIT = 20000

CLAIMS = (
    "wrong_null_item_link",
    "ignore_link_offset",
    "return_negative_next",
    "skip_unlink_call",
    "wrong_free_line",
    "wrong_free_tag",
)


def s32(v):
    v &= 0xFFFFFFFF
    return v - 0x100000000 if v >= 0x80000000 else v


def model(is_null_item, link_off, head_next, item_next_at_0, item_next_at_off, item_ptr, defect=None):
    if is_null_item:
        raw_next = link_off if defect == "wrong_null_item_link" else head_next
    else:
        raw_next = item_next_at_0 if defect == "ignore_link_offset" else item_next_at_off
    nxt = (raw_next & 0xFFFFFFFF) if defect == "return_negative_next" else (raw_next & 0xFFFFFFFF if s32(raw_next) > 0 else 0)
    unlinked = None if defect == "skip_unlink_call" else item_ptr
    tag = 0 if defect == "wrong_free_tag" else FREE_TAG
    line = 0xFFFFFFFF if defect == "wrong_free_line" else FREE_LINE
    free_call = (item_ptr, tag, line, 0)
    return (nxt, unlinked, free_call)


def fixed_cases():
    return [
        # null item with positive head next
        (True, 0x10, 0x123456, 0, 0),
        # null item with negative sentinel head next
        (True, 0x10, 0xFFFFFFFF, 0, 0),
        # non-null item with link_off=0x10, positive next
        (False, 0x10, 0x9999, 0x1111, 0x2222),
        # non-null item with negative next
        (False, 0x10, 0x9999, 0x1111, 0x80000001),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    for _ in range(count):
        is_null = rng.random() < 0.3
        off = rng.choice([0, 8, 0x10, 0x18])
        hn = rng.choice([0, 0xFFFFFFFF, rng.randint(1, 0x7FFFFFFF)])
        n0 = rng.randint(1, 0x7FFFFFFF)
        no = rng.choice([0, 0xFFFFFFFF, 0x80000000, rng.randint(1, 0x7FFFFFFF)])
        cases.append((is_null, off, hn, n0, no))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x52E600)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    list_buf = machine.alloc(0x20)
    item_buf = machine.alloc(0x40)
    state = {"unlink": None, "free": None}

    def h_unlink(e):
        state["unlink"] = e.mu.reg_read(UC_X86_REG_ECX)
        return 0

    def h_free(e):
        state["free"] = (e.arg(0), e.arg(1), e.arg(2), e.arg(3))
        return 0

    machine.hook(UNLINK_FN, h_unlink, 0)
    machine.hook(SMEM_FREE, h_free, 4)

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for is_null, off, hn, n0, no in cases:
        item_ptr = 0 if is_null else item_buf
        machine.w32(list_buf + 0, off)
        machine.w32(list_buf + 4, 0)
        machine.w32(list_buf + 8, hn)
        machine.w32(item_buf + 4, n0)
        machine.w32(item_buf + off + 4, no)
        state["unlink"] = None
        state["free"] = None
        eax = machine.call(FUNC, item_ptr, ecx=list_buf, limit=CALL_LIMIT)
        actuals.append((eax & 0xFFFFFFFF, state["unlink"], state["free"]))

    for idx, (c, act) in enumerate(zip(cases, actuals, strict=True)):
        item_ptr = 0 if c[0] else item_buf
        exp = model(*c, item_ptr)
        assert act == exp, f"case {idx} mismatch: actual={act} expected={exp}"

    if args.mutation_check:
        for defect in CLAIMS:
            caught = any(
                act != model(*c, 0 if c[0] else item_buf, defect=defect)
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
