#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_00552140: Scan a clamped 2-step grid in a rect and drop up to 32 items on valid tiles.

    cd tools/emu && .venv/bin/python grid_drop_items.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 00552140
"""

import argparse
import hashlib
import random
import struct
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_ESI

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x00552140
CHECK_TILE = 0x005502F0
ITEM_DROP_AT = 0x00559130
CALL_LIMIT = 100000

CLAIMS = (
    "no_clamp_w",
    "no_clamp_h",
    "step_one",
    "no_limit_32",
    "check_nonzero_not_one",
    "wrong_return",
)


def s32(v):
    v &= 0xFFFFFFFF
    return v - 0x100000000 if v >= 0x80000000 else v


def model(ecx_arg, edx_arg, rect, tile_answers, defect=None):
    rx, ry, rw, rh = rect
    w = rw if defect == "no_clamp_w" else (12 if s32(rw) > 12 else rw)
    h = rh if defect == "no_clamp_h" else (12 if s32(rh) > 12 else rh)
    x_end = (rx + w) & 0xFFFFFFFF
    y_end = (ry + h) & 0xFFFFFFFF
    step = 1 if defect == "step_one" else 2
    limit = 999 if defect == "no_limit_32" else 0x20

    checks = []
    drops = []
    cnt = 0
    ans_idx = 0
    x = (rx + 1) & 0xFFFFFFFF
    stop = False
    while x < x_end and not stop:
        y = (ry + 1) & 0xFFFFFFFF
        while y < y_end:
            checks.append((edx_arg, 1, 1, x, y))
            ans = tile_answers[ans_idx % len(tile_answers)]
            ans_idx += 1
            hit = (ans != 0) if defect == "check_nonzero_not_one" else (ans == 1)
            if hit:
                drops.append((ecx_arg, edx_arg, x, y, 0))
                cnt += 1
                if cnt >= limit:
                    stop = True
                    break
            y = (y + step) & 0xFFFFFFFF
        if stop:
            break
        x = (x + step) & 0xFFFFFFFF

    ret = 0 if defect == "wrong_return" else 1
    return (ret, tuple(checks), tuple(drops))


def fixed_cases():
    return [
        (0x11, 0x22, (10, 20, 0, 0), (1,)),
        (0x11, 0x22, (10, 20, 1, 5), (1,)),
        (0x100, 0x200, (100, 200, 20, 20), (1,)),
        (0x300, 0x400, (5, 5, 6, 6), (2, 0, 1, 3)),
        (0x500, 0x600, (50, 50, 0xFFFFFFFC, 4), (1,)),
        (0x700, 0x800, (10, 10, 16, 4), (1, 0)),
        (0x700, 0x800, (10, 10, 4, 16), (1, 0)),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    for _ in range(count):
        cases.append((
            rng.getrandbits(32),
            rng.getrandbits(32),
            (rng.randint(0, 5000), rng.randint(0, 5000), rng.randint(0, 18), rng.randint(0, 18)),
            tuple(rng.choice((0, 1, 1, 2)) for _ in range(12)),
        ))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x552140)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    rect_addr = machine.alloc(0x20)
    state = {"checks": [], "drops": [], "answers": (1,), "idx": 0}

    def on_check(e):
        assert e.mu.reg_read(UC_X86_REG_EAX) == rect_addr
        esi = e.mu.reg_read(UC_X86_REG_ESI)
        state["checks"].append((e.arg(0), e.arg(1), e.arg(2), e.r32(esi), e.r32(esi + 4)))
        ans = state["answers"][state["idx"] % len(state["answers"])]
        state["idx"] += 1
        return ans

    def on_drop(e):
        pt_ptr = e.arg(0)
        state["drops"].append((
            e.mu.reg_read(UC_X86_REG_ECX),
            e.mu.reg_read(UC_X86_REG_EDX),
            e.r32(pt_ptr),
            e.r32(pt_ptr + 4),
            e.arg(1),
        ))
        return 0

    machine.hook(CHECK_TILE, on_check, 3)
    machine.hook(ITEM_DROP_AT, on_drop, 2)

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for c, d, rect, answers in cases:
        machine.mu.mem_write(rect_addr, struct.pack("<4I", *(v & 0xFFFFFFFF for v in rect)))
        state["checks"].clear()
        state["drops"].clear()
        state["answers"] = answers
        state["idx"] = 0
        eax = machine.call(FUNC, rect_addr, ecx=c, edx=d, limit=CALL_LIMIT)
        actuals.append((eax & 0xFFFFFFFF, tuple(state["checks"]), tuple(state["drops"])))

    for idx, ((c, d, r, a), act) in enumerate(zip(cases, actuals, strict=True)):
        exp = model(c, d, r, a)
        assert act == exp, f"case {idx} mismatch: actual={act} expected={exp}"

    if args.mutation_check:
        for defect in CLAIMS:
            caught = any(
                act != model(c, d, r, a, defect=defect)
                for (c, d, r, a), act in zip(cases, actuals, strict=True)
            )
            assert caught, f"mutation not caught: {defect}"

    print(
        f"OK: {len(cases)} cases, {len(CLAIMS)} mutations"
        if args.mutation_check
        else f"OK: {len(cases)} cases"
    )


if __name__ == "__main__":
    main()
