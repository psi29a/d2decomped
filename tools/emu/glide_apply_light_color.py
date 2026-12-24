#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_0050dc30: Lookup light-table RGB channels and write 0xFFRRGGBB to [vertex+8].

    cd tools/emu && .venv/bin/python glide_apply_light_color.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 0050dc30
"""

import argparse
import hashlib
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x0050DC30
G_LIGHT_TBL = 0x00880B5C
CALL_LIMIT = 20000

CLAIMS = (
    "wrong_alpha_zero",
    "swap_c1_c3",
    "ignore_light_level",
    "wrong_row_shift",
    "skip_table_lookup",
    "wrong_vertex_offset",
)


def make_table():
    return bytes(((lvl * 37 + ch * 13 + 7) & 0xFF) for lvl in range(256) for ch in range(256))


def fixed_cases():
    return [
        0x00000000,
        0x11223344,
        0xAABBCC01,
        0xFF8040FF,
        0x01020304,
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    return [rng.getrandbits(32) for _ in range(count)]


def model(packed, table, defect=None):
    lvl = 0 if defect == "ignore_light_level" else (packed & 0xFF)
    row_off = (lvl << 7) if defect == "wrong_row_shift" else (lvl << 8)
    raw1 = (packed >> 8) & 0xFF
    raw2 = (packed >> 16) & 0xFF
    raw3 = (packed >> 24) & 0xFF
    if defect == "skip_table_lookup":
        c1, c2, c3 = raw1, raw2, raw3
    else:
        c1 = table[row_off + raw1]
        c2 = table[row_off + raw2]
        c3 = table[row_off + raw3]
    if defect == "swap_c1_c3":
        c1, c3 = c3, c1
    alpha = 0x00000000 if defect == "wrong_alpha_zero" else 0xFF000000
    color = alpha | (c1 << 16) | (c2 << 8) | c3
    if defect == "wrong_vertex_offset":
        return (color, 0xDEADBEEF)
    return (0xDEADBEEF, color)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x50DC30)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    table = make_table()
    tbl_addr = machine.alloc(len(table), zero=False)
    machine.mu.mem_write(tbl_addr, table)
    machine.w32(G_LIGHT_TBL, tbl_addr)
    vtx = machine.alloc(0x20)

    cases = fixed_cases() + gen_cases(args.count, args.seed)
    actuals = []
    for packed in cases:
        machine.w32(vtx + 4, 0xDEADBEEF)
        machine.w32(vtx + 8, 0xCAFEBABE)
        machine.call(FUNC, ecx=vtx, edx=packed, limit=CALL_LIMIT)
        act = (machine.r32(vtx + 4), machine.r32(vtx + 8))
        actuals.append(act)
        exp = model(packed, table)
        assert act == exp, f"mismatch {packed:#x}: got {act}, exp {exp}"

    if args.mutation_check:
        for claim in CLAIMS:
            caught = any(
                model(c, table, defect=claim) != act
                for c, act in zip(cases, actuals)
            )
            assert caught, f"mutation not caught: {claim}"
        print(f"OK {len(cases)} cases, {len(CLAIMS)}/{len(CLAIMS)} mutations caught")
    else:
        print(f"OK {len(cases)} cases")


if __name__ == "__main__":
    main()
