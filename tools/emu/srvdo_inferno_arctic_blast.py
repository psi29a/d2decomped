#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_005c9640: Skill srvdo 19 (Inferno / Arctic Blast).

    cd tools/emu && .venv/bin/python srvdo_inferno_arctic_blast.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 005c9640
"""

import argparse
import hashlib
import random
import struct
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x005C9640
DAT_TABLES = 0x00744304
FN_DISPATCH = 0x005C8CA0
SKILL_STRIDE = 0x23C
NUM_SKILLS = 8
NUM_MISSILES = 20
CALL_LIMIT = 20000

CLAIMS = (
    "allow_negative_skill",
    "off_by_one_skill_max",
    "wrong_row_stride",
    "skip_negative_missile_guard",
    "off_by_one_missile_max",
    "swap_level_missile",
)


def s16(v):
    v &= 0xFFFF
    return v - 0x10000 if v >= 0x8000 else v


def model(skill_id, level, missiles, cb_ret, defect=None):
    if skill_id < 0 and defect != "allow_negative_skill":
        return (0, ())
    max_s = NUM_SKILLS + 1 if defect == "off_by_one_skill_max" else NUM_SKILLS
    if skill_id >= max_s:
        return (0, ())
    if skill_id < 0 or skill_id >= len(missiles):
        return (cb_ret & 0xFFFFFFFF, (("dispatch", skill_id & 0xFFFFFFFF, level & 0xFFFFFFFF, 0),))
    idx = (skill_id + 1) % len(missiles) if defect == "wrong_row_stride" else skill_id
    m = s16(missiles[idx])
    if m < 0 and defect != "skip_negative_missile_guard":
        return (0, ())
    max_m = NUM_MISSILES + 1 if defect == "off_by_one_missile_max" else NUM_MISSILES
    if m >= max_m:
        return (0, ())
    if defect == "swap_level_missile":
        a1, a2 = m & 0xFFFFFFFF, level & 0xFFFFFFFF
    else:
        a1, a2 = level & 0xFFFFFFFF, m & 0xFFFFFFFF
    return (cb_ret & 0xFFFFFFFF, (("dispatch", skill_id & 0xFFFFFFFF, a1, a2),))


def fixed_cases():
    base = [3, 19, 20, -1, 0, 7, 12, 5]
    return [
        (-1, 5, base, 0x111),
        (NUM_SKILLS, 5, base, 0x222),
        (0, 10, base, 0x333),
        (1, 4, base, 0x444),
        (2, 4, base, 0x555),
        (3, 4, base, 0x666),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    for _ in range(count):
        missiles = [rng.choice([-1, 0, 5, 19, 20, rng.randint(0, 25)]) for _ in range(NUM_SKILLS)]
        cases.append((
            rng.choice([-1, 0, 1, 2, 3, 4, 5, 6, 7, NUM_SKILLS]),
            rng.randint(1, 40),
            missiles,
            rng.getrandbits(32),
        ))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x5C9640)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    tables = machine.alloc(0xC00)
    rows = machine.alloc(SKILL_STRIDE * (NUM_SKILLS + 2))
    machine.w32(DAT_TABLES, tables)
    machine.w32(tables + 0xBA0, NUM_SKILLS)
    machine.w32(tables + 0xB98, rows)
    machine.w32(tables + 0xB6C, NUM_MISSILES)

    state = {"events": [], "cb_ret": 0}

    def on_dispatch(e):
        state["events"].append(("dispatch", e.arg(0), e.arg(1), e.arg(2)))
        return state["cb_ret"]

    machine.hook(FN_DISPATCH, on_dispatch, 3)

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for skill_id, level, missiles, cb_ret in cases:
        state["events"].clear()
        state["cb_ret"] = cb_ret
        for i, m in enumerate(missiles):
            machine.mu.mem_write(rows + i * SKILL_STRIDE + 0x48, struct.pack("<h", s16(m)))
        ret = machine.call(FUNC, skill_id & 0xFFFFFFFF, level & 0xFFFFFFFF, limit=CALL_LIMIT) & 0xFFFFFFFF
        actuals.append((ret, tuple(state["events"])))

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
