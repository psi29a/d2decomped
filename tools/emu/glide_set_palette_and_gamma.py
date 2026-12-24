#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_0050bef0: Copy Glide palette (0x1000) and gamma table (0x4800), then apply.

    cd tools/emu && .venv/bin/python glide_set_palette_and_gamma.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 0050bef0
"""

import argparse
import hashlib
import random
import sys
from pathlib import Path

import emu

if not __debug__:
    sys.exit("glide_set_palette_and_gamma.py requires assertions; do not use python -O")

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x0050BEF0
G_PAL_DST = 0x0087F0D0
G_ARG_A = 0x008800D0
G_ARG_B = 0x008800D4
G_GAMMA_PTR = 0x00880454
FN_MEMCPY = 0x006829C0
FN_APPLY = 0x0050BE20
CALL_LIMIT = 20000

CLAIMS = (
    "swap_a_and_b",
    "wrong_pal_size",
    "wrong_pal_dst",
    "wrong_gamma_size",
    "skip_double_deref_gamma_dst",
    "skip_apply_call",
)


def fixed_cases():
    return [
        (0x1000, 0x2000, 1, 2),
        (0x3000, 0x4000, 0, 0xFFFFFFFF),
        (0x5000, 0x6000, 0x12345678, 0x9ABCDEF0),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    return [
        (
            rng.getrandbits(32),
            rng.getrandbits(32),
            rng.getrandbits(32),
            rng.getrandbits(32),
        )
        for _ in range(count)
    ]


def model(pal_src, gamma_src, arg_a, arg_b, gamma_ptr_slot, gamma_dst, defect=None):
    oa, ob = (arg_b, arg_a) if defect == "swap_a_and_b" else (arg_a, arg_b)
    pdst = (G_PAL_DST + 4) if defect == "wrong_pal_dst" else G_PAL_DST
    psz = 0x800 if defect == "wrong_pal_size" else 0x1000
    gdst = gamma_ptr_slot if defect == "skip_double_deref_gamma_dst" else gamma_dst
    gsz = 0x4000 if defect == "wrong_gamma_size" else 0x4800
    events = [
        ("memcpy", pdst, pal_src, psz),
        ("memcpy", gdst, gamma_src, gsz),
    ]
    if defect != "skip_apply_call":
        events.append(("apply",))
    return (oa, ob, tuple(events))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x50BEF0)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    gamma_ptr_slot = machine.alloc(0x10)
    gamma_dst = 0x22334400
    machine.w32(gamma_ptr_slot, gamma_dst)
    machine.w32(G_GAMMA_PTR, gamma_ptr_slot)
    state = {"events": []}

    def on_memcpy(e):
        state["events"].append(("memcpy", e.arg(0), e.arg(1), e.arg(2)))
        return e.arg(0)

    def on_apply(e):
        state["events"].append(("apply",))
        return 0

    machine.hook(FN_MEMCPY, on_memcpy, 0)
    machine.hook(FN_APPLY, on_apply, 0)

    cases = fixed_cases() + gen_cases(args.count, args.seed)
    actuals = []
    for pal_src, gamma_src, arg_a, arg_b in cases:
        state["events"] = []
        machine.call(FUNC, arg_a, arg_b, ecx=pal_src, edx=gamma_src, limit=CALL_LIMIT)
        act = (machine.r32(G_ARG_A), machine.r32(G_ARG_B), tuple(state["events"]))
        actuals.append(act)
        exp = model(pal_src, gamma_src, arg_a, arg_b, gamma_ptr_slot, gamma_dst)
        assert act == exp, f"mismatch {(pal_src, gamma_src, arg_a, arg_b)}: got {act}, exp {exp}"

    if args.mutation_check:
        for claim in CLAIMS:
            caught = any(
                model(*c, gamma_ptr_slot, gamma_dst, defect=claim) != act
                for c, act in zip(cases, actuals)
            )
            assert caught, f"mutation not caught: {claim}"
        print(f"OK {len(cases)} cases, {len(CLAIMS)}/{len(CLAIMS)} mutations caught")
    else:
        print(f"OK {len(cases)} cases")


if __name__ == "__main__":
    main()
