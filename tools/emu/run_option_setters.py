#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_0044d9f0: Initialize DAT_0070f414 = 1, run 52 option-setter callbacks at 0x0070f488, return DAT_0070f414.

    cd tools/emu && .venv/bin/python run_option_setters.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 0044d9f0
"""

import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x0044D9F0
DAT_FLAG = 0x0070F414
TABLE_BASE = 0x0070F488
NUM_SLOTS = 52
CALL_LIMIT = 50000

CLAIMS = (
    "skip_init_flag",
    "stop_at_first_null",
    "off_by_one_short",
    "wrong_ecx_arg",
    "reverse_order",
    "return_constant_one",
)


def model(ctx, init_flag, active_slots, mut_slot, mut_val, defect=None):
    flag = init_flag if defect == "skip_init_flag" else 1
    limit = NUM_SLOTS - 1 if defect == "off_by_one_short" else NUM_SLOTS
    slots = range(limit - 1, -1, -1) if defect == "reverse_order" else range(limit)
    events = []
    for i in slots:
        if i not in active_slots:
            if defect == "stop_at_first_null":
                break
            continue
        arg_ecx = 0 if defect == "wrong_ecx_arg" else (ctx & 0xFFFFFFFF)
        events.append((i, arg_ecx, flag & 0xFFFFFFFF))
        if i == mut_slot:
            flag = mut_val & 0xFFFFFFFF
    ret = 1 if defect == "return_constant_one" else (flag & 0xFFFFFFFF)
    return (ret, tuple(events))


def fixed_cases():
    return [
        (0x11223344, 0, frozenset({0, 2, 51}), 2, 0),
        (0x55667788, 99, frozenset({1, 10, 51}), -1, 0),
        (0xABCDEF01, 0, frozenset(), -1, 0),
        (0x00001000, 7, frozenset({0, 51}), 51, 0x42),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    for _ in range(count):
        k = rng.randint(0, 8)
        active = frozenset(rng.sample(range(NUM_SLOTS), k))
        mut_slot = rng.choice(list(active)) if active and rng.choice((True, False)) else -1
        cases.append((
            rng.getrandbits(32),
            rng.getrandbits(32),
            active,
            mut_slot,
            rng.getrandbits(32),
        ))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x44D9F0)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    stubs_mem = machine.alloc(NUM_SLOTS * 16)
    state = {"events": [], "mut_slot": -1, "mut_val": 0}
    slot_addrs = []
    for idx in range(NUM_SLOTS):
        addr = stubs_mem + idx * 16

        def make_cb(slot_idx):
            def cb(e):
                ecx = e.mu.reg_read(UC_X86_REG_ECX)
                cur_flag = e.r32(DAT_FLAG)
                state["events"].append((slot_idx, ecx, cur_flag))
                if slot_idx == state["mut_slot"]:
                    e.w32(DAT_FLAG, state["mut_val"])
                return 0
            return cb

        machine.hook(addr, make_cb(idx), 0)
        slot_addrs.append(addr)

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for ctx, init_flag, active, mut_slot, mut_val in cases:
        for i in range(NUM_SLOTS):
            machine.w32(TABLE_BASE + 4 * i, slot_addrs[i] if i in active else 0)
        machine.w32(DAT_FLAG, init_flag)
        state["events"].clear()
        state["mut_slot"] = mut_slot
        state["mut_val"] = mut_val
        eax = machine.call(FUNC, ecx=ctx, limit=CALL_LIMIT)
        actuals.append((eax & 0xFFFFFFFF, tuple(state["events"])))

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
