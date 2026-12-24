#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_005cbf30: Skill srvst 50 (Quick Strike).

    cd tools/emu && .venv/bin/python srvst_quick_strike.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 005cbf30
"""

import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x005CBF30
FN_GET_TARGET = 0x00553540
FN_MEMSET = 0x00681EF0
FN_STRIKE = 0x0057DBF0
CALL_LIMIT = 20000

CLAIMS = (
    "return_one_no_target",
    "wrong_memset_size",
    "no_zero_record",
    "wrong_flags_0x80",
    "swap_game_unit",
    "return_zero_on_success",
)


def model(game, unit, target, defect=None):
    if defect == "swap_game_unit":
        g, u = unit & 0xFFFFFFFF, game & 0xFFFFFFFF
    else:
        g, u = game & 0xFFFFFFFF, unit & 0xFFFFFFFF
    events = [("get_target", g, u)]
    if (target & 0xFFFFFFFF) == 0:
        ret = 1 if defect == "return_one_no_target" else 0
        return (ret, tuple(events))
    msz = 0x60 if defect == "wrong_memset_size" else 0x70
    events.append(("memset", 0, msz))
    zeroed = defect != "no_zero_record"
    flags = 0x40 if defect == "wrong_flags_0x80" else 0x80
    events.append(("strike", g, u, target & 0xFFFFFFFF, zeroed, flags))
    ret = 0 if defect == "return_zero_on_success" else 1
    return (ret, tuple(events))


def fixed_cases():
    return [
        (0x1000, 0x2000, 0),
        (0x1000, 0x2000, 0x3000),
        (0xAAAA, 0xBBBB, 0xCCCC),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    for _ in range(count):
        cases.append((
            rng.getrandbits(32),
            rng.getrandbits(32),
            rng.choice([0, rng.getrandbits(32)]),
        ))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x5CBF30)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    state = {"events": [], "target": 0, "rec_ptr": None}

    def on_get_target(e):
        state["events"].append(("get_target", e.arg(0), e.arg(1)))
        return state["target"]

    def on_memset(e):
        dst, val, cnt = e.arg(0), e.arg(1), e.arg(2)
        state["rec_ptr"] = dst
        state["events"].append(("memset", val, cnt))
        e.mu.mem_write(dst, bytes([val & 0xFF]) * cnt)
        return dst

    def on_strike(e):
        g = e.mu.reg_read(UC_X86_REG_ECX)
        u = e.mu.reg_read(UC_X86_REG_EDX)
        tgt, rec, flags = e.arg(0), e.arg(1), e.arg(2)
        zeroed = (rec == state["rec_ptr"]) and (e.read(rec, 0x70) == bytes(0x70))
        state["events"].append(("strike", g, u, tgt, zeroed, flags))
        return 0

    machine.hook(FN_GET_TARGET, on_get_target, 2)
    machine.hook(FN_MEMSET, on_memset, 0)
    machine.hook(FN_STRIKE, on_strike, 3)

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for game, unit, target in cases:
        state["events"].clear()
        state["target"] = target
        state["rec_ptr"] = None
        ret = machine.call(FUNC, 0, 0, ecx=game, edx=unit, limit=CALL_LIMIT) & 0xFFFFFFFF
        actuals.append((ret, tuple(state["events"])))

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
