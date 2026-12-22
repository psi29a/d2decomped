#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_0061dc20: LvlPrest KillEdge (+6) byte accessor.

    cd tools/emu && .venv/bin/python lvlprest_kill_edge.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 0061dc20
"""

import argparse
import hashlib
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x0061DC20
G_DATA_TABLES = 0x00744304
STRIDE = 0x220
NUM_ROWS = 6
CALL_LIMIT = 20000

CLAIMS = (
    "allow_zero_id",
    "unsigned_negative_check",
    "off_by_one_upper_bound",
    "wrong_field_offset_5",
    "wrong_field_offset_7",
    "wrong_stride",
)


def s32(v):
    v &= 0xFFFFFFFF
    return v - 0x100000000 if (v & 0x80000000) else v


def model(row_id, row_bytes, defect=None):
    sid = s32(row_id)
    if defect == "allow_zero_id":
        lo_ok = sid >= 0
    elif defect == "unsigned_negative_check":
        lo_ok = (row_id & 0xFFFFFFFF) > 0
    else:
        lo_ok = sid > 0
    hi_ok = (sid <= NUM_ROWS) if defect == "off_by_one_upper_bound" else (sid < NUM_ROWS)
    if defect == "unsigned_negative_check" and sid < 0:
        return 0xFF
    if not (lo_ok and hi_ok):
        return 0
    if defect == "wrong_stride" and sid >= 2:
        return row_bytes[sid - 1][6]
    off = 5 if defect == "wrong_field_offset_5" else (7 if defect == "wrong_field_offset_7" else 6)
    if sid == NUM_ROWS:
        return 0xAA
    return row_bytes[sid][off]


def fixed_cases():
    return [0, 0xFFFFFFFF, 1, 2, NUM_ROWS - 1, NUM_ROWS, NUM_ROWS + 1]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    for _ in range(count):
        cases.append(rng.choice((-5, -1, 0, 1, 2, 3, 4, 5, 6, 7, 100)) & 0xFFFFFFFF)
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x61DC20)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    tables = machine.alloc(0xD00)
    rows = machine.alloc((NUM_ROWS + 1) * STRIDE)
    machine.w32(G_DATA_TABLES, tables)
    machine.w32(tables + 0xC58, rows)
    machine.w32(tables + 0xC5C, NUM_ROWS)

    row_bytes = []
    for i in range(NUM_ROWS):
        vals = {5: 0x10 + i, 6: 0x20 + i * 3, 7: 0x40 + i}
        row_bytes.append(vals)
        for off, b in vals.items():
            machine.mu.mem_write(rows + i * STRIDE + off, bytes([b]))
    machine.mu.mem_write(rows + NUM_ROWS * STRIDE + 6, bytes([0xAA]))

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for rid in cases:
        eax = machine.call(FUNC, rid & 0xFFFFFFFF, limit=CALL_LIMIT)
        actuals.append(eax & 0xFF)

    for idx, (c, act) in enumerate(zip(cases, actuals, strict=True)):
        exp = model(c, row_bytes)
        assert act == exp, f"case {idx} mismatch: id={c:#x} actual={act:#x} expected={exp:#x}"

    if args.mutation_check:
        for defect in CLAIMS:
            caught = any(
                act != model(c, row_bytes, defect=defect)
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
