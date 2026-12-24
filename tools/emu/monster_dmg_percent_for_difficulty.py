#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_0057c3e0: Read a monster's per-difficulty damage percentage byte from monstats.

    cd tools/emu && .venv/bin/python monster_dmg_percent_for_difficulty.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 0057c3e0
"""

import argparse
import hashlib
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x0057C3E0
DEFAULT_PCT = 0x64
OFF_UNIT_DATA = 0x14
OFF_GAME_DIFF = 0x6D
OFF_MONSTATS_BASE = 0xA0
CALL_LIMIT = 20000

CLAIMS = (
    "wrong_non_monster_default",
    "accept_type_zero",
    "nonzero_on_null_mdata",
    "nonzero_on_null_monstats",
    "ignore_difficulty_index",
    "sign_extend_result_byte",
)


def fixed_cases():
    return [
        ("null_unit", 0, 0, (10, 20, 30)),
        ("wrong_type", 0, 0, (10, 20, 30)),
        ("wrong_type", 2, 1, (10, 20, 30)),
        ("null_mdata", 1, 0, (10, 20, 30)),
        ("null_monstats", 1, 1, (10, 20, 30)),
        ("valid", 1, 0, (100, 150, 200)),
        ("valid", 1, 1, (100, 150, 200)),
        ("valid", 1, 2, (100, 150, 250)),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    out = []
    for _ in range(count):
        kind = rng.choice(["null_unit", "wrong_type", "null_mdata", "null_monstats", "valid", "valid", "valid"])
        utype = 1 if kind != "wrong_type" else rng.choice([0, 2, 3, 4, 5])
        diff = rng.randint(0, 2)
        vals = (rng.randint(0, 255), rng.randint(0, 255), rng.randint(0, 255))
        out.append((kind, utype, diff, vals))
    return out


def model(kind, utype, diff, vals, defect=None):
    if kind == "null_unit":
        return 0 if defect == "wrong_non_monster_default" else DEFAULT_PCT
    if kind == "wrong_type":
        if defect == "accept_type_zero" and utype == 0:
            return vals[diff]
        return 0 if defect == "wrong_non_monster_default" else DEFAULT_PCT
    if kind == "null_mdata":
        return DEFAULT_PCT if defect == "nonzero_on_null_mdata" else 0
    if kind == "null_monstats":
        return DEFAULT_PCT if defect == "nonzero_on_null_monstats" else 0
    idx = 0 if defect == "ignore_difficulty_index" else diff
    v = vals[idx] & 0xFF
    if defect == "sign_extend_result_byte" and v >= 0x80:
        return (v - 0x100) & 0xFFFFFFFF
    return v


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x57C3E0)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    unit = machine.alloc(0x40)
    mdata = machine.alloc(0x20)
    monstats = machine.alloc(0x100)
    game = machine.alloc(0x80)

    cases = fixed_cases() + gen_cases(args.count, args.seed)
    actuals = []
    for kind, utype, diff, vals in cases:
        machine.mu.mem_write(game + OFF_GAME_DIFF, bytes([diff & 0xFF]))
        machine.mu.mem_write(monstats + OFF_MONSTATS_BASE, bytes(vals))
        machine.w32(unit, utype)
        if kind == "null_unit":
            u_arg = 0
        elif kind == "null_mdata":
            u_arg = unit
            machine.w32(unit + OFF_UNIT_DATA, 0)
        elif kind == "null_monstats":
            u_arg = unit
            machine.w32(unit + OFF_UNIT_DATA, mdata)
            machine.w32(mdata, 0)
        else:
            u_arg = unit
            machine.w32(unit + OFF_UNIT_DATA, mdata)
            machine.w32(mdata, monstats)
        ret = machine.call(FUNC, game, ecx=u_arg, limit=CALL_LIMIT)
        actuals.append(ret)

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
