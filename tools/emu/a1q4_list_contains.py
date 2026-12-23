#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_005947e0: Linear membership test over one of two Act 1 Q4 dword arrays.

    cd tools/emu && .venv/bin/python a1q4_list_contains.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 005947e0
"""

import argparse
import hashlib
import random
import struct
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x005947E0
CALL_LIMIT = 20000

CLAIMS = (
    "invert_flag_branch",
    "skip_last_element",
    "always_return_zero",
    "always_return_one",
    "compare_low16_only",
    "wrong_branch1_offset",
)


def fixed_cases():
    # (flag, val, arr0, arr1)
    return [
        (0, 0x11223344, [], [0x11223344]),
        (1, 0x11223344, [0x11223344], []),
        (0, 0x00010042, [0x00020042, 0x00030042], []),
        (0, 0xDEADBEEF, [0x1111, 0x2222, 0xDEADBEEF], [0x3333]),
        (1, 0xCAFEBABE, [0x1111], [0xAAAA, 0xBBBB, 0xCAFEBABE]),
        (2, 0x55555555, [0x55555555], [0x55555555]),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = []
    for _ in range(count):
        a0 = [rng.getrandbits(32) for _ in range(rng.randint(0, 10))]
        a1 = [rng.getrandbits(32) for _ in range(rng.randint(0, 10))]
        flag = rng.choice((0, 1, 2))
        active = a1 if flag != 0 else a0
        if active and rng.random() < 0.5:
            val = rng.choice(active)
        else:
            val = rng.getrandbits(32)
        cases.append((flag, val, a0, a1))
    return cases


def model(flag, val, arr0, arr1, defect=None):
    if defect == "always_return_zero":
        return 0
    if defect == "always_return_one":
        return 1
    use_one = (flag == 0) if defect == "invert_flag_branch" else (flag != 0)
    arr = arr1 if use_one else arr0
    if defect == "wrong_branch1_offset" and use_one:
        arr = arr[1:]
    if defect == "skip_last_element":
        arr = arr[:-1]
    v = val & 0xFFFFFFFF
    for x in arr:
        if defect == "compare_low16_only":
            if (x & 0xFFFF) == (v & 0xFFFF):
                return 1
        elif (x & 0xFFFFFFFF) == v:
            return 1
    return 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x5947E0)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    buf = machine.alloc(0x80)

    cases = fixed_cases() + gen_cases(args.count, args.seed)
    actuals = []
    for flag, val, arr0, arr1 in cases:
        machine.mu.mem_write(buf, bytes(0x80))
        for i, x in enumerate(arr0):
            machine.w32(buf + i * 4, x)
        machine.mu.mem_write(buf + 0x30, struct.pack("<H", len(arr0)))
        for i, x in enumerate(arr1):
            machine.w32(buf + 0x34 + i * 4, x)
        machine.mu.mem_write(buf + 0x64, struct.pack("<H", len(arr1)))
        eax = machine.call(FUNC, flag, ecx=buf, regs={"esi": val}, limit=CALL_LIMIT)
        actuals.append(eax & 0xFFFFFFFF)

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
