#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_00527b00: Look up a Unicode glyph code via CRT bsearch over a 4-byte table.

    cd tools/emu && .venv/bin/python unicode_bsearch_glyph.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 00527b00
"""

import argparse
import hashlib
import random
import struct
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x00527B00
G_COUNT = 0x00882B20
G_TABLE = 0x00882B24
CALL_LIMIT = 50000

CLAIMS = (
    "threshold_le_0x20",
    "threshold_lt_0x1f",
    "miss_returns_zero",
    "return_key_instead_of_val",
    "sign_extend_hit",
    "always_identity",
)


def fixed_cases():
    tbl = [(0x1001, 0x0020), (0x8002, 0x0041), (0x9003, 0x007A), (0xFFFF, 0x1234)]
    return [
        (0x0000, tbl),
        (0x001F, tbl),
        (0x0020, tbl),
        (0x0041, tbl),
        (0x0042, tbl),
        (0x1234, tbl),
        (0x0020, []),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = []
    for _ in range(count):
        n = rng.randint(0, 12)
        keys = sorted(rng.sample(range(0x20, 0x2000), n))
        tbl = [(rng.getrandbits(16), k) for k in keys]
        pick = rng.randint(0, 3)
        if pick == 0:
            code = rng.randint(0, 0x1F)
        elif pick == 1 and keys:
            code = rng.choice(keys)
        else:
            code = rng.randint(0x20, 0x2000)
        cases.append((code, tbl))
    return cases


def model(code, table, defect=None):
    code &= 0xFFFF
    if defect == "always_identity":
        return code
    if defect == "threshold_le_0x20":
        if code <= 0x20:
            return code
    elif defect == "threshold_lt_0x1f":
        if code < 0x1F:
            return code
    else:
        if code < 0x20:
            return code
    for val, key in table:
        if key == code:
            if defect == "return_key_instead_of_val":
                return key
            if defect == "sign_extend_hit":
                return (val - 0x10000) & 0xFFFFFFFF if (val & 0x8000) else val
            return val
    return 0 if defect == "miss_returns_zero" else 0xFFFFFFFF


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x527B00)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    buf = machine.alloc(256 * 4)

    cases = fixed_cases() + gen_cases(args.count, args.seed)
    actuals = []
    for code, table in cases:
        raw = b"".join(struct.pack("<HH", v, k) for v, k in table)
        if raw:
            machine.mu.mem_write(buf, raw)
        machine.mu.mem_write(G_COUNT, struct.pack("<H", len(table)))
        machine.w32(G_TABLE, buf if table else 0)
        eax = machine.call(FUNC, regs={"eax": code}, limit=CALL_LIMIT)
        actuals.append(eax & 0xFFFFFFFF)

    for idx, (c, act) in enumerate(zip(cases, actuals, strict=True)):
        exp = model(*c)
        assert act == exp, f"case {idx} mismatch: actual={act:#x} expected={exp:#x}"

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
