#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_0040fb50: Initialize Storm intrusive list head at ECX.

    cd tools/emu && .venv/bin/python log_list_head_init.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 0040fb50
"""

import argparse
import hashlib
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x0040FB50
CALL_LIMIT = 20000

CLAIMS = (
    "no_zero_head_0",
    "link_points_to_obj",
    "no_invert_tail_8",
    "invert_obj_not_plus4",
    "return_zero",
    "return_plus4",
)


def model(obj_ptr, init0, defect=None):
    w0 = (init0 & 0xFFFFFFFF) if defect == "no_zero_head_0" else 0
    link = obj_ptr if defect == "link_points_to_obj" else (obj_ptr + 4)
    if defect == "no_invert_tail_8":
        w8 = (obj_ptr + 4) & 0xFFFFFFFF
    elif defect == "invert_obj_not_plus4":
        w8 = (~obj_ptr) & 0xFFFFFFFF
    else:
        w8 = (~(obj_ptr + 4)) & 0xFFFFFFFF
    if defect == "return_zero":
        ret = 0
    elif defect == "return_plus4":
        ret = (obj_ptr + 4) & 0xFFFFFFFF
    else:
        ret = obj_ptr & 0xFFFFFFFF
    return (ret, w0, link & 0xFFFFFFFF, w8)


def fixed_cases():
    return [
        (0, 0xDEADBEEF, 0x11111111, 0x22222222),
        (0x10, 0xCAFEBABE, 0x33333333, 0x44444444),
        (0x20, 0x0, 0xFFFFFFFF, 0x55555555),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    for _ in range(count):
        cases.append((
            rng.randrange(0, 0x200, 4),
            rng.getrandbits(32),
            rng.getrandbits(32),
            rng.getrandbits(32),
        ))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x40FB50)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    arena = machine.alloc(0x300)

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for off, init0, init4, init8 in cases:
        obj_ptr = arena + off
        machine.w32(obj_ptr, init0)
        machine.w32(obj_ptr + 4, init4)
        machine.w32(obj_ptr + 8, init8)
        ret = machine.call(FUNC, ecx=obj_ptr, limit=CALL_LIMIT) & 0xFFFFFFFF
        actuals.append((
            ret,
            machine.r32(obj_ptr),
            machine.r32(obj_ptr + 4),
            machine.r32(obj_ptr + 8),
        ))

    for idx, ((off, init0, _, _), act) in enumerate(zip(cases, actuals, strict=True)):
        exp = model(arena + off, init0)
        assert act == exp, f"case {idx} mismatch: actual={act} expected={exp}"

    if args.mutation_check:
        for defect in CLAIMS:
            caught = any(
                act != model(arena + off, init0, defect=defect)
                for (off, init0, _, _), act in zip(cases, actuals, strict=True)
            )
            assert caught, f"mutation not caught: {defect}"

    print(
        f"OK: {len(cases)} cases, {len(CLAIMS)} mutations"
        if args.mutation_check
        else f"OK: {len(cases)} cases"
    )


if __name__ == "__main__":
    main()
