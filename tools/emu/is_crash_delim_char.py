#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_004055d0: Crash-report delimiter character predicate (" \t\n:").

    cd tools/emu && .venv/bin/python is_crash_delim_char.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 004055d0
"""

import argparse
import hashlib
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x004055D0
CALL_LIMIT = 20000

CLAIMS = (
    "drop_space",
    "drop_tab",
    "drop_newline",
    "drop_colon",
    "accept_cr",
    "use_full_ecx_instead_of_cl",
)


def model(ecx_val, defect=None):
    delims = {0x20, 0x09, 0x0A, 0x3A}
    if defect == "drop_space":
        delims.remove(0x20)
    elif defect == "drop_tab":
        delims.remove(0x09)
    elif defect == "drop_newline":
        delims.remove(0x0A)
    elif defect == "drop_colon":
        delims.remove(0x3A)
    elif defect == "accept_cr":
        delims.add(0x0D)
    ch = (ecx_val & 0xFFFFFFFF) if defect == "use_full_ecx_instead_of_cl" else (ecx_val & 0xFF)
    return 1 if ch in delims else 0


def fixed_cases():
    return [0x00, 0x09, 0x0A, 0x0D, 0x20, 0x3A, 0x12345620, 0x41]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    for _ in range(count):
        cases.append(rng.getrandbits(32))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x4055D0)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    cases = gen_cases(args.count, args.seed)
    actuals = []
    for c in cases:
        eax = machine.call(FUNC, ecx=c & 0xFFFFFFFF, limit=CALL_LIMIT)
        actuals.append(eax & 0xFFFFFFFF)

    for idx, (c, act) in enumerate(zip(cases, actuals, strict=True)):
        exp = model(c)
        assert act == exp, f"case {idx} mismatch: ecx={c:#x} actual={act} expected={exp}"

    if args.mutation_check:
        for defect in CLAIMS:
            caught = any(
                act != model(c, defect=defect)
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
