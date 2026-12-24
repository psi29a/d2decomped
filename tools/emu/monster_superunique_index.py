#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_005a03a0: Monster SuperUnique index getter (signed 16-bit at data +0x26).

    cd tools/emu && .venv/bin/python monster_superunique_index.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 005a03a0
"""

import argparse
import hashlib
import random
import struct
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x005A03A0
CALL_LIMIT = 20000

CLAIMS = (
    "skip_null_unit_guard",
    "skip_monster_type_check",
    "skip_null_data_guard",
    "wrong_flag_mask",
    "zero_extend_index",
    "return_zero_instead_of_neg1",
)


def s16_to_u32(w):
    w &= 0xFFFF
    return (w - 0x10000) & 0xFFFFFFFF if (w & 0x8000) else w


def model(has_unit, unit_type, has_data, flags_byte, su_u16, defect=None):
    miss = 0 if defect == "return_zero_instead_of_neg1" else 0xFFFFFFFF
    if not has_unit:
        return 0 if defect == "skip_null_unit_guard" else miss
    if unit_type != 1 and defect != "skip_monster_type_check":
        return miss
    if not has_data:
        return 0 if defect == "skip_null_data_guard" else miss
    mask = 4 if defect == "wrong_flag_mask" else 2
    if (flags_byte & mask) == 0:
        return miss
    if defect == "zero_extend_index":
        return su_u16 & 0xFFFF
    return s16_to_u32(su_u16)


def fixed_cases():
    return [
        (False, 1, True, 0x02, 5),
        (True, 0, True, 0x02, 5),
        (True, 1, False, 0x02, 5),
        (True, 1, True, 0x04, 5),
        (True, 1, True, 0x02, 0x001A),
        (True, 1, True, 0x02, 0x8001),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    for _ in range(count):
        cases.append((
            rng.choice((False, True, True)),
            rng.choice((0, 1, 1, 2)),
            rng.choice((False, True, True)),
            rng.choice((0x00, 0x01, 0x02, 0x04, 0x06, 0xFF)),
            rng.getrandbits(16),
        ))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x5A03A0)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    unit = machine.alloc(0x40)
    mdata = machine.alloc(0x40)

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for has_unit, unit_type, has_data, flags_byte, su_u16 in cases:
        machine.w32(unit, unit_type & 0xFFFFFFFF)
        machine.w32(unit + 0x14, mdata if has_data else 0)
        machine.mu.mem_write(mdata + 0x16, bytes([flags_byte & 0xFF]))
        machine.mu.mem_write(mdata + 0x26, struct.pack("<H", su_u16 & 0xFFFF))
        eax = machine.call(FUNC, edx=(unit if has_unit else 0), limit=CALL_LIMIT)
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
