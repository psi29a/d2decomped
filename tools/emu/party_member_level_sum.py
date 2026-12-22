#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_00540890: Return a unit's level or sum of party member levels.

    cd tools/emu && .venv/bin/python party_member_level_sum.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 00540890
"""

import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x00540890
FN_PARTY_ID = 0x00554630
FN_STAT_GET = 0x00625480
FN_PARTY_ITER = 0x005405A0
CB_LEVEL_SUM = 0x005404C0
CALL_LIMIT = 20000

CLAIMS = (
    "wrong_no_party_sentinel",
    "wrong_stat_id",
    "wrong_stat_layer",
    "wrong_callback_addr",
    "ignore_accumulated_sum",
    "swap_game_unit_args",
)


def fixed_cases():
    return [
        (0x10001000, 0x20002000, 0xFFFF, 42, 100),
        (0x10001000, 0x20002000, 0x0001FFFF, 99, 250),
        (0x10001000, 0x20002000, 0x0000, 10, 123),
        (0x10001000, 0x20002000, 0x0005, 10, 0),
        (0x30003000, 0x40004000, 0xFFFE, 77, 888),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    return [
        (
            rng.getrandbits(32),
            rng.getrandbits(32),
            rng.choice((0xFFFF, 0x1234FFFF, 0, 1, 2, rng.getrandbits(16))),
            rng.getrandbits(32),
            rng.getrandbits(32),
        )
        for _ in range(count)
    ]


def model(game, unit, party_ret, stat_ret, acc_val, defect=None):
    events = [("party_id", unit & 0xFFFFFFFF)]
    sentinel = 0xFFFE if defect == "wrong_no_party_sentinel" else 0xFFFF
    if (party_ret & 0xFFFF) == sentinel:
        stat_id = 0x0D if defect == "wrong_stat_id" else 0x0C
        layer = 1 if defect == "wrong_stat_layer" else 0
        events.append(("stat_get", unit & 0xFFFFFFFF, stat_id, layer))
        return (stat_ret & 0xFFFFFFFF, tuple(events))
    cb = 0x005404C4 if defect == "wrong_callback_addr" else CB_LEVEL_SUM
    g_arg, u_arg = (unit, game) if defect == "swap_game_unit_args" else (game, unit)
    events.append(("iter", g_arg & 0xFFFFFFFF, u_arg & 0xFFFFFFFF, cb, 0))
    ret = 0 if defect == "ignore_accumulated_sum" else (acc_val & 0xFFFFFFFF)
    return (ret, tuple(events))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x540890)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    state = {"events": [], "party_ret": 0, "stat_ret": 0, "acc_val": 0}

    def on_party_id(e):
        state["events"].append(("party_id", e.mu.reg_read(UC_X86_REG_ECX) & 0xFFFFFFFF))
        return state["party_ret"]

    def on_stat_get(e):
        state["events"].append(("stat_get", e.arg(0), e.arg(1), e.arg(2)))
        return state["stat_ret"]

    def on_iter(e):
        ecx = e.mu.reg_read(UC_X86_REG_ECX) & 0xFFFFFFFF
        edx = e.mu.reg_read(UC_X86_REG_EDX) & 0xFFFFFFFF
        cb = e.arg(0)
        acc_ptr = e.arg(1)
        init_val = e.r32(acc_ptr)
        state["events"].append(("iter", ecx, edx, cb, init_val))
        e.w32(acc_ptr, state["acc_val"])
        return 0

    machine.hook(FN_PARTY_ID, on_party_id, 0)
    machine.hook(FN_STAT_GET, on_stat_get, 3)
    machine.hook(FN_PARTY_ITER, on_iter, 2)

    cases = fixed_cases() + gen_cases(args.count, args.seed)
    actuals = []
    for game, unit, party_ret, stat_ret, acc_val in cases:
        state["events"].clear()
        state["party_ret"] = party_ret
        state["stat_ret"] = stat_ret
        state["acc_val"] = acc_val
        eax = machine.call(FUNC, ecx=game, edx=unit, limit=CALL_LIMIT)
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
