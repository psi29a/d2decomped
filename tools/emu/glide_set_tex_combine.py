#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_00509460: Update Glide grTexCombine state with cached mode guard.

    cd tools/emu && .venv/bin/python glide_set_tex_combine.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 00509460
"""

import argparse
import hashlib
import random
import sys
from pathlib import Path

import emu

if not __debug__:
    sys.exit("glide_set_tex_combine.py requires assertions; do not use python -O")

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x00509460
G_TEX_STATE = 0x0072F254
G_FN_TEX_COMBINE = 0x0087EAD0
CALL_LIMIT = 20000

CLAIMS = (
    "skip_redundant_check",
    "wrong_mode1_args",
    "wrong_mode0_args",
    "call_for_other_modes",
    "skip_store_state_mode1",
    "skip_store_state_other",
)


def fixed_cases():
    return [
        (0, 0),
        (1, 1),
        (0, 1),
        (1, 0),
        (0, 2),
        (2, 0),
        (2, 3),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    return [
        (rng.choice((0, 1, 2, 3, 0xFFFFFFFF)), rng.choice((0, 1, 2, 3, 0xFFFFFFFF)))
        for _ in range(count)
    ]


def model(prev_mode, new_mode, defect=None):
    if prev_mode == new_mode and defect != "skip_redundant_check":
        return (prev_mode, ())
    calls = []
    if new_mode == 1:
        args = (0, 3, 8, 3, 8, 0, 1) if defect == "wrong_mode1_args" else (0, 3, 8, 3, 8, 0, 0)
        calls.append(args)
        out = prev_mode if defect == "skip_store_state_mode1" else new_mode
        return (out, tuple(calls))
    if new_mode == 0:
        args = (0, 1, 0, 1, 0, 0, 1) if defect == "wrong_mode0_args" else (0, 1, 0, 1, 0, 0, 0)
        calls.append(args)
        return (new_mode, tuple(calls))
    if defect == "call_for_other_modes":
        calls.append((0, 1, 0, 1, 0, 0, 0))
    out = prev_mode if defect == "skip_store_state_other" else new_mode
    return (out, tuple(calls))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x509460)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    state = {"calls": []}

    def on_tex_combine(e):
        state["calls"].append(tuple(e.arg(i) for i in range(7)))
        return 0

    stub_a = emu.STUB + 16 * (len(machine.slots) + 1)
    machine.slots[stub_a] = ("grTexCombine", lambda e: (on_tex_combine(e), 7))
    machine.w32(G_FN_TEX_COMBINE, stub_a)

    cases = fixed_cases() + gen_cases(args.count, args.seed)
    actuals = []
    for prev_mode, new_mode in cases:
        state["calls"] = []
        machine.w32(G_TEX_STATE, prev_mode)
        machine.call(FUNC, ecx=new_mode, limit=CALL_LIMIT)
        act = (machine.r32(G_TEX_STATE), tuple(state["calls"]))
        actuals.append(act)
        exp = model(prev_mode, new_mode)
        assert act == exp, f"mismatch {(prev_mode, new_mode)}: got {act}, exp {exp}"

    if args.mutation_check:
        for claim in CLAIMS:
            caught = any(
                model(*c, defect=claim) != act
                for c, act in zip(cases, actuals)
            )
            assert caught, f"mutation not caught: {claim}"
        print(f"OK {len(cases)} cases, {len(CLAIMS)}/{len(CLAIMS)} mutations caught")
    else:
        print(f"OK {len(cases)} cases")


if __name__ == "__main__":
    main()
