#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_0052a2a0: Export big integer up to n bytes via FUN_00423b30 and zero-fill tail via FUN_0041d300.

    cd tools/emu && .venv/bin/python sbig_export_padded.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 0052a2a0
"""

import argparse
import hashlib
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x0052A2A0
SBIG_TO_BIN = 0x00423B30
ZERO_FILL = 0x0041D300
CALL_LIMIT = 20000

CLAIMS = (
    "skip_zero_fill",
    "zero_fill_when_equal",
    "wrong_zero_offset",
    "wrong_zero_len",
    "return_requested_n",
    "swap_export_args",
)


def model(num, out_ptr, req_n, written, defect=None):
    num &= 0xFFFFFFFF
    out_ptr &= 0xFFFFFFFF
    req_n &= 0xFFFFFFFF
    written &= 0xFFFFFFFF
    exp_call = (out_ptr, num, req_n) if defect == "swap_export_args" else (num, out_ptr, req_n)
    if defect == "skip_zero_fill":
        zf = None
    elif defect == "zero_fill_when_equal":
        zf = ((out_ptr + written) & 0xFFFFFFFF, (req_n - written) & 0xFFFFFFFF) if written <= req_n else None
    elif written < req_n:
        z_ptr = out_ptr if defect == "wrong_zero_offset" else ((out_ptr + written) & 0xFFFFFFFF)
        z_len = req_n if defect == "wrong_zero_len" else ((req_n - written) & 0xFFFFFFFF)
        zf = (z_ptr, z_len)
    else:
        zf = None
    ret = req_n if defect == "return_requested_n" else written
    return (ret, exp_call, zf)


def fixed_cases():
    return [
        (0x1111, 0x20000, 32, 0),
        (0x2222, 0x20000, 32, 16),
        (0x3333, 0x20000, 32, 32),
        (0x4444, 0x20000, 32, 40),
        (0x5555, 0x20000, 0, 0),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    for _ in range(count):
        req_n = rng.choice((0, 1, 16, 32, 64, rng.randint(1, 256)))
        written = rng.choice((0, req_n, max(0, req_n - 1), req_n + 1, rng.randint(0, req_n + 10)))
        cases.append((rng.getrandbits(32), rng.getrandbits(32), req_n, written))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x52A2A0)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    state = {"written": 0, "exp": None, "zf": None}

    def h_export(e):
        state["exp"] = (e.arg(0), e.arg(1), e.arg(2))
        e.w32(e.arg(3), state["written"])
        return 0

    def h_zero(e):
        state["zf"] = (e.arg(0), e.arg(1))
        return 0

    machine.hook(SBIG_TO_BIN, h_export, 4)
    machine.hook(ZERO_FILL, h_zero, 2)

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for num, out_ptr, req_n, written in cases:
        state["written"] = written
        state["exp"] = None
        state["zf"] = None
        eax = machine.call(FUNC, req_n, ecx=num, edx=out_ptr, limit=CALL_LIMIT)
        actuals.append((eax & 0xFFFFFFFF, state["exp"], state["zf"]))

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
