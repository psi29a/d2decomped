#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_004fae00: Close the eight primary MPQ archive handles, then tail-call close_expansion_mpqs.

    cd tools/emu && .venv/bin/python close_mpq_archives.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 004fae00
"""

import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x004FAE00
CLOSE_ARCHIVE = 0x005173AC
CLOSE_EXP_MPQS = 0x004FAD70
SLOTS = (
    0x007D561C,
    0x007D5624,
    0x007D5608,
    0x007D560C,
    0x007D5620,
    0x007D5634,
    0x007D5604,
    0x007D5630,
)
CALL_LIMIT = 20000

CLAIMS = (
    "skip_close",
    "skip_zero",
    "wrong_order",
    "close_zero_slot",
    "skip_tail",
    "skip_last_slot",
)


def model(handles, exp_ret, defect=None):
    closed = []
    after = list(handles)
    order = list(range(len(SLOTS)))
    if defect == "wrong_order":
        order[0], order[1] = order[1], order[0]
    if defect == "skip_last_slot":
        order = order[:-1]
    for i in order:
        h = after[i]
        if h != 0 or defect == "close_zero_slot":
            if defect != "skip_close":
                closed.append(h)
            if defect != "skip_zero":
                after[i] = 0
    tail_called = defect != "skip_tail"
    ret = exp_ret if tail_called else 0
    return (ret & 0xFFFFFFFF, tuple(closed), tuple(after), tail_called)


def fixed_cases():
    return [
        ((0, 0, 0, 0, 0, 0, 0, 0), 0x11),
        ((1, 2, 3, 4, 5, 6, 7, 8), 0x22),
        ((0x10, 0, 0x30, 0, 0, 0x60, 0, 0x80), 0x33),
        ((0, 0, 0, 0, 0, 0, 0, 0xDEAD), 0),
        ((0xAA, 0xBB, 0, 0, 0, 0, 0, 0), 0xFFFFFFFF),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    for _ in range(count):
        handles = tuple(
            0 if rng.random() < 0.4 else rng.randint(1, 0x7FFFFFFF)
            for _ in range(len(SLOTS))
        )
        cases.append((handles, rng.getrandbits(32)))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x4FAE00)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    state = {"closed": [], "tail": False, "exp_ret": 0}

    def on_close(e):
        state["closed"].append(e.mu.reg_read(UC_X86_REG_ECX))
        return 0

    def on_tail(e):
        state["tail"] = True
        return state["exp_ret"]

    machine.hook(CLOSE_ARCHIVE, on_close, 0)
    machine.hook(CLOSE_EXP_MPQS, on_tail, 0)

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for handles, exp_ret in cases:
        for addr, val in zip(SLOTS, handles, strict=True):
            machine.w32(addr, val)
        state["closed"].clear()
        state["tail"] = False
        state["exp_ret"] = exp_ret
        eax = machine.call(FUNC, limit=CALL_LIMIT)
        after = tuple(machine.r32(a) for a in SLOTS)
        actuals.append((eax & 0xFFFFFFFF, tuple(state["closed"]), after, state["tail"]))

    for idx, ((h, r), act) in enumerate(zip(cases, actuals, strict=True)):
        exp = model(h, r)
        assert act == exp, f"case {idx} mismatch: actual={act} expected={exp}"

    if args.mutation_check:
        for defect in CLAIMS:
            caught = any(
                act != model(h, r, defect=defect)
                for (h, r), act in zip(cases, actuals, strict=True)
            )
            assert caught, f"mutation not caught: {defect}"

    print(
        f"OK: {len(cases)} cases, {len(CLAIMS)} mutations"
        if args.mutation_check
        else f"OK: {len(cases)} cases"
    )


if __name__ == "__main__":
    main()
