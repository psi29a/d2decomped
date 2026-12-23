#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_004a7300: Add CharStats.txt +0x3c attack-rating bonus to EAX for valid player unit ECX.

    cd tools/emu && .venv/bin/python player_attack_rating_bonus.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 004a7300
"""

import argparse
import hashlib
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x004A7300
DAT_TABLES = 0x00744304
ROW_STRIDE = 0xC4
NUM_CLASSES = 7
CALL_LIMIT = 20000

CLAIMS = (
    "skip_unit_type_check",
    "skip_neg_class_check",
    "off_by_one_upper_bound",
    "wrong_row_stride",
    "wrong_field_offset",
    "replace_instead_of_add",
)


def s32(v):
    v &= 0xFFFFFFFF
    return v - 0x100000000 if v >= 0x80000000 else v


def model(has_unit, unit_type, class_id, base_ar, bonuses, alt_bonuses, has_table, defect=None):
    base_ar &= 0xFFFFFFFF
    if not has_unit:
        return base_ar
    if unit_type != 0 and defect != "skip_unit_type_check":
        return base_ar
    cid = s32(class_id)
    if cid < 0 and defect != "skip_neg_class_check":
        return base_ar
    upper = NUM_CLASSES + 1 if defect == "off_by_one_upper_bound" else NUM_CLASSES
    if cid >= upper:
        return base_ar
    if not has_table:
        return base_ar
    if cid < 0 or cid >= NUM_CLASSES:
        bonus = 0x7777
    elif defect == "wrong_row_stride":
        bonus = bonuses[0] if cid == 0 else alt_bonuses[cid]
    elif defect == "wrong_field_offset":
        bonus = alt_bonuses[cid]
    else:
        bonus = bonuses[cid]
    if defect == "replace_instead_of_add":
        return bonus & 0xFFFFFFFF
    return (base_ar + bonus) & 0xFFFFFFFF


def fixed_cases():
    return [
        (False, 0, 0, 100, True),
        (True, 1, 0, 100, True),
        (True, 0, -1, 100, True),
        (True, 0, NUM_CLASSES, 100, True),
        (True, 0, 0, 100, False),
        (True, 0, 0, 100, True),
        (True, 0, 3, 250, True),
        (True, 0, 6, 0xFFFFFFF0, True),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    for _ in range(count):
        cases.append((
            rng.choice((False, True, True, True)),
            rng.choice((0, 0, 0, 1, 2)),
            rng.choice((-2, -1, 0, 1, 2, 3, 4, 5, 6, 7, 8)),
            rng.getrandbits(32),
            True,
        ))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x4A7300)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    unit = machine.alloc(0x20)
    tables = machine.alloc(0xC00)
    rows = machine.alloc((NUM_CLASSES + 2) * ROW_STRIDE)
    machine.w32(DAT_TABLES, tables)
    machine.w32(tables + 0xBC8, NUM_CLASSES)

    bonuses = [10, 25, 40, 55, 70, 85, 100]
    alt_bonuses = [11, 26, 41, 56, 71, 86, 101]
    for i in range(NUM_CLASSES):
        machine.w32(rows + i * ROW_STRIDE + 0x38, alt_bonuses[i])
        machine.w32(rows + i * ROW_STRIDE + 0x3C, bonuses[i])

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for has_unit, unit_type, class_id, base_ar, has_table in cases:
        machine.w32(unit, unit_type)
        machine.w32(unit + 4, class_id)
        machine.w32(tables + 0xBC4, rows if has_table else 0)
        ret = machine.call(
            FUNC,
            ecx=(unit if has_unit else 0),
            regs={"eax": base_ar},
            limit=CALL_LIMIT,
        ) & 0xFFFFFFFF
        actuals.append(ret)

    for idx, (c, act) in enumerate(zip(cases, actuals, strict=True)):
        exp = model(c[0], c[1], c[2], c[3], bonuses, alt_bonuses, c[4])
        assert act == exp, f"case {idx} mismatch: actual={act} expected={exp}"

    if args.mutation_check:
        for defect in CLAIMS:
            caught = any(
                act != model(c[0], c[1], c[2], c[3], bonuses, alt_bonuses, c[4], defect=defect)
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
