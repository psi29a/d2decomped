#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_005cc1f0: Server skill srvdo 94 (Submerge) animation-frame check and unit field clear.

    cd tools/emu && .venv/bin/python skill_srvdo_submerge.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 005cc1f0
"""

import argparse
import hashlib
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x005CC1F0
GET_FRAME = 0x00621810
CALL_LIMIT = 20000

CLAIMS = (
    "skip_byte_4e_clear",
    "wrong_byte_offset",
    "always_zero_3c",
    "never_zero_3c",
    "strict_lt_zero",
    "return_zero",
)


def s32(v):
    v &= 0xFFFFFFFF
    return v - 0x100000000 if (v & 0x80000000) else v


def model(frame, init_4c, init_3c, defect=None):
    if defect == "skip_byte_4e_clear":
        out_4c = init_4c & 0xFFFFFFFF
    elif defect == "wrong_byte_offset":
        out_4c = init_4c & 0x00FFFFFF
    else:
        out_4c = init_4c & 0xFF00FFFF

    f = s32(frame)
    if defect == "always_zero_3c":
        out_3c = 0
    elif defect == "never_zero_3c":
        out_3c = init_3c & 0xFFFFFFFF
    elif defect == "strict_lt_zero":
        out_3c = 0 if f < 0 else (init_3c & 0xFFFFFFFF)
    else:
        out_3c = 0 if f <= 0 else (init_3c & 0xFFFFFFFF)

    ret = 0 if defect == "return_zero" else 1
    return (ret, out_4c, out_3c)


def fixed_cases():
    return [
        (-5, 0xAABBCCDD, 0x12345678),
        (0, 0xAABBCCDD, 0x12345678),
        (1, 0xAABBCCDD, 0x12345678),
        (0x7FFFFFFF, 0x11223344, 0xCAFEBABE),
        (0x80000000, 0xFFFFFFFF, 0x99887766),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    for _ in range(count):
        frame = rng.choice((-100, -1, 0, 1, 2, 50, rng.getrandbits(32)))
        cases.append((frame, rng.getrandbits(32), rng.getrandbits(32)))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x5CC1F0)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    unit = machine.alloc(0x100)
    state = {"frame": 0}

    def h_get_frame(e):
        assert e.arg(0) == unit
        e.w32(e.arg(1), state["frame"])
        e.w32(e.arg(2), 0x10)
        return 0

    machine.hook(GET_FRAME, h_get_frame, 3)

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for frame, init_4c, init_3c in cases:
        machine.w32(unit + 0x4C, init_4c)
        machine.w32(unit + 0x3C, init_3c)
        state["frame"] = frame & 0xFFFFFFFF
        eax = machine.call(FUNC, 0, 0, ecx=0xDEADBEEF, edx=unit, limit=CALL_LIMIT)
        actuals.append((eax & 0xFFFFFFFF, machine.r32(unit + 0x4C), machine.r32(unit + 0x3C)))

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
