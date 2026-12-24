#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_006c4430: Storm SCMD TSList destructor (clear list and unlink terminator).

    cd tools/emu && .venv/bin/python scmd_list_dtor.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 006c4430
"""

import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x006C4430
UNLINK_ALL = 0x006C43F0
CALL_LIMIT = 20000

CLAIMS = (
    "skip_clear_call",
    "unlink_when_next_null",
    "wrong_neg_prev_decode",
    "skip_next_prev_update",
    "skip_zero_term_next",
    "skip_zero_term_prev",
)


def fixed_cases():
    return [
        ("null", 0x11111111, 0x22222222),
        ("neg", 0x33333333, 0x44444444),
        ("pos", 0x55555555, 0x66666666),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    return [
        (rng.choice(["null", "neg", "pos"]), rng.getrandbits(32), rng.getrandbits(32))
        for _ in range(count)
    ]


def model(mode, init_slot, init_nxt_prev, list_addr, nxt_addr, slot_addr, defect=None):
    cleared = () if defect == "skip_clear_call" else (list_addr,)
    term = list_addr + 4
    if mode == "null":
        if defect == "unlink_when_next_null":
            return (cleared, 0, 0, nxt_addr, init_nxt_prev)
        return (cleared, 0, init_nxt_prev, init_slot, init_nxt_prev)
    if mode == "neg":
        prev_enc = (~slot_addr) & 0xFFFFFFFF
        slot_out = init_slot if defect == "wrong_neg_prev_decode" else nxt_addr
        nxt_prev_out = init_nxt_prev if defect == "skip_next_prev_update" else prev_enc
        term_next = nxt_addr if defect == "skip_zero_term_next" else 0
        term_prev = prev_enc if defect == "skip_zero_term_prev" else 0
        return (cleared, term_next, term_prev, slot_out, nxt_prev_out)
    prev_val = 0x100
    orig_nxt_4 = (prev_val + term - slot_addr) & 0xFFFFFFFF
    slot_out = nxt_addr
    nxt_prev_out = orig_nxt_4 if defect == "skip_next_prev_update" else prev_val
    term_next = nxt_addr if defect == "skip_zero_term_next" else 0
    term_prev = prev_val if defect == "skip_zero_term_prev" else 0
    return (cleared, term_next, term_prev, slot_out, nxt_prev_out)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x6C4430)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    list_addr = machine.alloc(0x20)
    nxt_addr = machine.alloc(0x20)
    slot_addr = machine.alloc(0x20)
    cleared = []

    def on_unlink_all(e):
        cleared.append(e.mu.reg_read(UC_X86_REG_ECX))
        return 0

    machine.hook(UNLINK_ALL, on_unlink_all, 0)

    cases = fixed_cases() + gen_cases(args.count, args.seed)
    actuals = []
    term = list_addr + 4
    for mode, init_slot, init_nxt_prev in cases:
        cleared.clear()
        machine.w32(slot_addr, init_slot)
        machine.w32(nxt_addr, 0)
        if mode == "null":
            machine.w32(term, 0)
            machine.w32(term + 4, init_nxt_prev)
            machine.w32(nxt_addr + 4, init_nxt_prev)
        elif mode == "neg":
            machine.w32(term, nxt_addr)
            machine.w32(term + 4, (~slot_addr) & 0xFFFFFFFF)
            machine.w32(nxt_addr + 4, init_nxt_prev)
        else:
            prev_val = 0x100
            machine.w32(term, nxt_addr)
            machine.w32(term + 4, prev_val)
            machine.w32(nxt_addr + 4, (prev_val + term - slot_addr) & 0xFFFFFFFF)
        machine.call(FUNC, ecx=list_addr, limit=CALL_LIMIT)
        actuals.append((
            tuple(cleared),
            machine.r32(term),
            machine.r32(term + 4),
            machine.r32(slot_addr),
            machine.r32(nxt_addr + 4),
        ))

    for idx, (c, act) in enumerate(zip(cases, actuals, strict=True)):
        exp = model(*c, list_addr, nxt_addr, slot_addr)
        assert act == exp, f"case {idx} mismatch: actual={act} expected={exp}"

    if args.mutation_check:
        for defect in CLAIMS:
            caught = any(
                act != model(*c, list_addr, nxt_addr, slot_addr, defect=defect)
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
