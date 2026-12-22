#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_0040b0c0: Zero network statistics block 0x75b7a0..0x75bfb7 and tail-jump 0x40adb0.

    cd tools/emu && .venv/bin/python net_stats_init.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 0040b0c0
"""

import argparse
import hashlib
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x0040B0C0
TAIL_FN = 0x0040ADB0
STATS_BASE = 0x0075B7A0
STATS_SIZE = 0x818
TAIL_ECX = 0x007076C0
CALL_LIMIT = 20000

CLAIMS = (
    "skip_first_dword",
    "short_rep_movsd",
    "skip_tail_dwords",
    "overwrite_past_end",
    "wrong_tail_ecx",
    "skip_tail_call",
)


def model(fill_val, tail_ret, defect=None):
    pre = fill_val
    post = 0 if defect == "overwrite_past_end" else fill_val
    first = fill_val if defect == "skip_first_dword" else 0
    last_rep = fill_val if defect == "short_rep_movsd" else 0
    tail_d = fill_val if defect == "skip_tail_dwords" else 0
    all_zero = (first == 0 and last_rep == 0 and tail_d == 0)
    if defect == "skip_tail_call":
        return (0, None, pre, post, first, last_rep, tail_d, all_zero)
    tecx = (TAIL_ECX + 4) if defect == "wrong_tail_ecx" else TAIL_ECX
    return (tail_ret, tecx, pre, post, first, last_rep, tail_d, all_zero)


def fixed_cases():
    return [
        (0xA5A5A5A5, 0x11),
        (0x12345678, 0x42),
        (0xFFFFFFFF, 0x99),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    for _ in range(count):
        cases.append((rng.randint(1, 0xFFFFFFFF), rng.randint(1, 0xFFFF)))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x40B0C0)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    state = {"ret": 0, "ecx": None}

    def h_tail(e):
        state["ecx"] = e.mu.reg_read(UC_X86_REG_ECX)
        return state["ret"]

    machine.hook(TAIL_FN, h_tail, 0)

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for fill_val, tail_ret in cases:
        fill_bytes = fill_val.to_bytes(4, "little") * (STATS_SIZE // 4)
        machine.w32(STATS_BASE - 4, fill_val)
        machine.mu.mem_write(STATS_BASE, fill_bytes)
        machine.w32(STATS_BASE + STATS_SIZE, fill_val)
        state["ret"] = tail_ret
        state["ecx"] = None
        ret = machine.call(FUNC, limit=CALL_LIMIT)
        buf = machine.read(STATS_BASE, STATS_SIZE)
        actuals.append((
            ret,
            state["ecx"],
            machine.r32(STATS_BASE - 4),
            machine.r32(STATS_BASE + STATS_SIZE),
            machine.r32(STATS_BASE),
            machine.r32(0x0075BF9C),
            machine.r32(0x0075BFB4),
            all(b == 0 for b in buf),
        ))

    for idx, (c, act) in enumerate(zip(cases, actuals, strict=True)):
        exp = model(*c)
        assert act == exp, f"case {idx} mismatch: actual={act} expected={exp}"

    if args.mutation_check:
        for defect in CLAIMS:
            caught = any(act != model(*c, defect=defect) for c, act in zip(cases, actuals, strict=True))
            assert caught, f"mutation not caught: {defect}"

    print(
        f"OK: {len(cases)} cases, {len(CLAIMS)} mutations"
        if args.mutation_check
        else f"OK: {len(cases)} cases"
    )


if __name__ == "__main__":
    main()
