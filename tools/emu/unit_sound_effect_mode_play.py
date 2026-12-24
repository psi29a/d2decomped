#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_004ca230: Guard unit/arg1/arg2 non-zero and forward S->C 0x9a effect to FUN_004ca060.

    cd tools/emu && .venv/bin/python unit_sound_effect_mode_play.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 004ca230
"""

import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x004CA230
PLAY_IMPL = 0x004CA060
CALL_LIMIT = 20000

CLAIMS = (
    "skip_unit_null_check",
    "skip_arg1_zero_check",
    "skip_arg2_zero_check",
    "wrong_zero_inserted_arg",
    "swap_arg1_arg2",
    "return_zero_on_call",
)


def model(unit, sfx_id, arg0, arg1, arg2, arg3, impl_ret, defect=None):
    unit &= 0xFFFFFFFF
    sfx_id &= 0xFFFFFFFF
    arg0 &= 0xFFFFFFFF
    arg1 &= 0xFFFFFFFF
    arg2 &= 0xFFFFFFFF
    arg3 &= 0xFFFFFFFF
    if unit == 0 and defect != "skip_unit_null_check":
        return (0, ())
    if arg1 == 0 and defect != "skip_arg1_zero_check":
        return (0, ())
    if arg2 == 0 and defect != "skip_arg2_zero_check":
        return (0, ())
    zarg = 1 if defect == "wrong_zero_inserted_arg" else 0
    a1, a2 = (arg2, arg1) if defect == "swap_arg1_arg2" else (arg1, arg2)
    ret = 0 if defect == "return_zero_on_call" else (impl_ret & 0xFFFFFFFF)
    return (ret, (("play", unit, sfx_id, arg0, zarg, a1, a2, arg3),))


def fixed_cases():
    return [
        (0, 10, 1, 2, 3, 4, 0x99),
        (0x1000, 10, 1, 0, 3, 4, 0x99),
        (0x1000, 10, 1, 2, 0, 4, 0x99),
        (0x1000, 10, 0, 2, 3, 0, 0x99),
        (0x2000, 0x55, 0x11, 0x22, 0x33, 0x44, 1),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    for _ in range(count):
        cases.append((
            rng.choice((0, rng.randint(1, 0x7FFFFFFF), rng.randint(1, 0x7FFFFFFF))),
            rng.getrandbits(16),
            rng.getrandbits(16),
            rng.choice((0, rng.randint(1, 0xFFFF), rng.randint(1, 0xFFFF))),
            rng.choice((0, rng.randint(1, 0xFFFF), rng.randint(1, 0xFFFF))),
            rng.getrandbits(16),
            rng.getrandbits(32),
        ))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x4CA230)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    state = {"events": [], "impl_ret": 0}

    def on_play(e):
        state["events"].append((
            "play",
            e.mu.reg_read(UC_X86_REG_ECX),
            e.mu.reg_read(UC_X86_REG_EDX),
            e.arg(0),
            e.arg(1),
            e.arg(2),
            e.arg(3),
            e.arg(4),
        ))
        return state["impl_ret"]

    machine.hook(PLAY_IMPL, on_play, 5)

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for unit, sfx_id, arg0, arg1, arg2, arg3, impl_ret in cases:
        state["events"].clear()
        state["impl_ret"] = impl_ret
        ret = machine.call(
            FUNC,
            arg0,
            arg1,
            arg2,
            arg3,
            ecx=unit,
            edx=sfx_id,
            limit=CALL_LIMIT,
        ) & 0xFFFFFFFF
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
