#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_0052e710: Enter table CS (+0x50), look up key via FUN_0052e650, unlock on miss.

    cd tools/emu && .venv/bin/python hash_table_lock_lookup.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 0052e710
"""

import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x0052E710
LOOKUP_FN = 0x0052E650
IAT_LEAVE_CS = 0x006CC214
IAT_ENTER_CS = 0x006CC218
STUB_ENTER = 0x00401000
STUB_LEAVE = 0x00401010
CALL_LIMIT = 20000

CLAIMS = (
    "skip_enter_cs",
    "invert_flag_lock_val",
    "wrong_lookup_args",
    "leave_cs_on_hit",
    "skip_leave_cs_on_miss",
    "skip_zero_out_on_miss",
)


def model(key, flag, entry, defect=None):
    events = []
    if defect != "skip_enter_cs":
        events.append(("enter", 0x50))
    lock_val = 1 if flag != 0 else 0xFFFFFFFF
    if defect == "invert_flag_lock_val":
        lock_val = 0xFFFFFFFF if flag != 0 else 1
    lk_arg = (0, 0x44) if defect == "wrong_lookup_args" else (key & 0xFFFFFFFF, 0x44)
    events.append(("lookup", lk_arg[0], lk_arg[1], lock_val))
    if entry == 0:
        if defect != "skip_leave_cs_on_miss":
            events.append(("leave", 0x50))
        out_val = lock_val if defect == "skip_zero_out_on_miss" else 0
    else:
        if defect == "leave_cs_on_hit":
            events.append(("leave", 0x50))
        out_val = lock_val
    return (tuple(events), out_val, entry & 0xFFFFFFFF)


def fixed_cases():
    return [
        (0x1111, 0, 0),
        (0x2222, 1, 0),
        (0x3333, 0, 0xAABBCCDD),
        (0x4444, 1, 0x12345678),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    for _ in range(count):
        cases.append((
            rng.getrandbits(32),
            rng.choice([0, 1, rng.randint(2, 100)]),
            rng.choice([0, rng.randint(1, 0xFFFFFFFF)]),
        ))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x52E710)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    table = machine.alloc(0x80)
    out_box = machine.alloc(0x10)
    machine.w32(IAT_ENTER_CS, STUB_ENTER)
    machine.w32(IAT_LEAVE_CS, STUB_LEAVE)
    state = {"events": [], "entry": 0}

    def on_enter(e):
        state["events"].append(("enter", e.arg(0) - table))
        return 0

    def on_leave(e):
        state["events"].append(("leave", e.arg(0) - table))
        return 0

    def on_lookup(e):
        assert e.mu.reg_read(UC_X86_REG_ECX) == table
        state["events"].append(("lookup", e.arg(0), e.arg(1) - table, e.r32(out_box)))
        return state["entry"]

    machine.hook(STUB_ENTER, on_enter, 1)
    machine.hook(STUB_LEAVE, on_leave, 1)
    machine.hook(LOOKUP_FN, on_lookup, 2)

    cases = gen_cases(args.count, args.seed)
    observed = []
    for key, flag, entry in cases:
        state["events"].clear()
        state["entry"] = entry
        machine.w32(out_box, 0x55555555)

        ret = machine.call(FUNC, key, out_box, flag, ecx=table, limit=CALL_LIMIT)
        got = (tuple(state["events"]), machine.r32(out_box), ret)
        want = model(key, flag, entry)
        assert got == want, f"mismatch: {got} != {want}"
        observed.append(got)

    print(f"OK: {len(cases)} cases matched FUN_{FUNC:08x}")
    if args.mutation_check:
        for claim in CLAIMS:
            caught = any(
                model(*case, defect=claim) != obs
                for case, obs in zip(cases, observed)
            )
            assert caught, f"mutation {claim} was not caught"
        print(f"MUTATION-CHECK OK: {len(CLAIMS)}/{len(CLAIMS)} caught")


if __name__ == "__main__":
    main()
