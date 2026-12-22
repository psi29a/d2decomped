#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_00409a60: Pure leaf pool block promote-to-head when prev!=0 and s32([prev+8])>=s32([pool+0x1c]).

    cd tools/emu && .venv/bin/python pool_block_promote_head.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 00409a60
"""

import argparse
import hashlib
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x00409A60
CALL_LIMIT = 20000

CLAIMS = (
    "skip_null_prev_guard",
    "strict_gt_threshold",
    "unsigned_threshold_cmp",
    "skip_tail_update",
    "skip_old_head_prev_update",
    "skip_clear_block_prev",
)


def s32(v):
    v &= 0xFFFFFFFF
    return v - 0x100000000 if v >= 0x80000000 else v


def model(has_prev, has_next, prev_cnt, thresh, defect=None):
    # Symbolic list of 4 nodes: head(H), prev(P), block(B), next(N)
    # Initial links:
    # if not has_prev: B is already head -> [B, N] (or [B])
    # if has_prev: H <-> P <-> B <-> N (or H <-> P <-> B if not has_next)
    if not has_prev:
        if defect == "skip_null_prev_guard":
            return ("err",)
        return (
            "B",
            "N" if has_next else "B",
            0,
            "N" if has_next else 0,
            "H_unchanged",
            "P_unchanged",
            "B" if has_next else "N_none",
        )

    if defect == "unsigned_threshold_cmp":
        promote = (prev_cnt & 0xFFFFFFFF) >= (thresh & 0xFFFFFFFF)
    elif defect == "strict_gt_threshold":
        promote = s32(prev_cnt) > s32(thresh)
    else:
        promote = s32(prev_cnt) >= s32(thresh)

    if not promote:
        return (
            "H",
            "N" if has_next else "B",
            "P",
            "N" if has_next else 0,
            0,
            "B",
            "B" if has_next else "N_none",
        )

    new_head = "B"
    new_tail = ("N" if has_next else ("B" if defect == "skip_tail_update" else "P"))
    b_prev = "P" if defect == "skip_clear_block_prev" else 0
    b_next = "H"
    h_prev = 0 if defect == "skip_old_head_prev_update" else "B"
    p_next = "N" if has_next else 0
    n_prev = "P" if has_next else "N_none"
    return (new_head, new_tail, b_prev, b_next, h_prev, p_next, n_prev)


def fixed_cases():
    return [
        (False, True, 10, 5),
        (True, True, 5, 5),
        (True, False, 10, 5),
        (True, True, 4, 5),
        (True, True, -1, 0),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    for _ in range(count):
        cases.append((
            rng.choice((False, True, True, True)),
            rng.choice((False, True)),
            rng.choice((-5, -1, 0, 1, 5, 10, rng.randint(-100, 100))),
            rng.choice((-5, -1, 0, 1, 5, 10, rng.randint(-100, 100))),
        ))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x409A60)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    pool = machine.alloc(0x40)
    n_h = machine.alloc(0x20)
    n_p = machine.alloc(0x20)
    n_b = machine.alloc(0x20)
    n_n = machine.alloc(0x20)
    names = {0: 0, n_h: "H", n_p: "P", n_b: "B", n_n: "N"}

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for has_prev, has_next, prev_cnt, thresh in cases:
        machine.w32(pool + 0x1C, thresh & 0xFFFFFFFF)
        machine.w32(n_p + 0x08, prev_cnt & 0xFFFFFFFF)
        if not has_prev:
            machine.w32(pool + 0x28, n_b)
            machine.w32(pool + 0x2C, n_n if has_next else n_b)
            machine.w32(n_b + 0x0C, 0)
            machine.w32(n_b + 0x10, n_n if has_next else 0)
            machine.w32(n_n + 0x0C, n_b)
            machine.w32(n_h + 0x0C, 0x11111111)
            machine.w32(n_p + 0x10, 0x22222222)
        else:
            machine.w32(pool + 0x28, n_h)
            machine.w32(pool + 0x2C, n_n if has_next else n_b)
            machine.w32(n_h + 0x0C, 0)
            machine.w32(n_h + 0x10, n_p)
            machine.w32(n_p + 0x0C, n_h)
            machine.w32(n_p + 0x10, n_b)
            machine.w32(n_b + 0x0C, n_p)
            machine.w32(n_b + 0x10, n_n if has_next else 0)
            machine.w32(n_n + 0x0C, n_b)

        machine.call(FUNC, regs={"eax": n_b, "edx": pool}, limit=CALL_LIMIT)

        got_h = names.get(machine.r32(pool + 0x28), "?")
        got_t = names.get(machine.r32(pool + 0x2C), "?")
        got_bp = names.get(machine.r32(n_b + 0x0C), "?")
        got_bn = names.get(machine.r32(n_b + 0x10), "?")
        got_hp = "H_unchanged" if not has_prev else names.get(machine.r32(n_h + 0x0C), "?")
        got_pn = "P_unchanged" if not has_prev else names.get(machine.r32(n_p + 0x10), "?")
        got_np = names.get(machine.r32(n_n + 0x0C), "?") if has_next else "N_none"
        actuals.append((got_h, got_t, got_bp, got_bn, got_hp, got_pn, got_np))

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
