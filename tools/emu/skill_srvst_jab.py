#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_005da8f0: Jab server start skill handler (srvst 5).

    cd tools/emu && .venv/bin/python skill_srvst_jab.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 005da8f0
"""

import argparse
import hashlib
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x005DA8F0
GET_TARGET = 0x00553540
SGPT_ADDR = 0x00744304
SKILLS_BASE_OFF = 0xB98
SKILLS_COUNT_OFF = 0xBA0
SKILL_STRIDE = 0x23C
CALL_LIMIT = 20000

CLAIMS = (
    "allow_negative_skill_id",
    "off_by_one_upper_bound",
    "wrong_record_stride",
    "ignore_null_record",
    "swap_callee_args",
    "raw_target_return",
)


def s32(v):
    v &= 0xFFFFFFFF
    return v - 0x100000000 if v >= 0x80000000 else v


def model(game, unit, skill_id, slvl, skills_base, skills_count, target_ret, defect=None):
    sid = s32(skill_id)
    cnt = s32(skills_count)
    if sid < 0 and defect != "allow_negative_skill_id":
        return (0, None)
    if defect == "off_by_one_upper_bound":
        if sid > cnt:
            return (0, None)
    else:
        if sid >= cnt:
            return (0, None)
    stride = 0x238 if defect == "wrong_record_stride" else SKILL_STRIDE
    rec = (sid * stride + skills_base) & 0xFFFFFFFF
    if rec == 0 and defect != "ignore_null_record":
        return (0, None)
    call_args = (unit, game) if defect == "swap_callee_args" else (game, unit)
    ret = (target_ret & 0xFFFFFFFF) if defect == "raw_target_return" else (1 if (target_ret & 0xFFFFFFFF) != 0 else 0)
    return (ret, call_args)


def fixed_cases():
    return [
        (0x1000, 0x2000, -1, 1, 0x300000, 100, 0x5555),
        (0x1000, 0x2000, 10, 1, 0x300000, 10, 0x5555),
        (0x1000, 0x2000, 1, 1, (-SKILL_STRIDE) & 0xFFFFFFFF, 10, 0x5555),
        (0x1111, 0x2222, 5, 3, 0x300000, 100, 0x9999),
        (0x1111, 0x2222, 5, 3, 0x300000, 100, 0),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    for _ in range(count):
        game = rng.getrandbits(32)
        unit = rng.getrandbits(32)
        cnt = rng.randint(1, 400)
        sid = rng.choice([-1, 0, cnt - 1, cnt, rng.randint(0, cnt)])
        slvl = rng.randint(0, 40)
        base = rng.choice([0, (-sid * SKILL_STRIDE) & 0xFFFFFFFF, rng.randint(0x10000, 0x70000000)])
        target = rng.choice([0, 1, rng.getrandbits(32)])
        cases.append((game, unit, sid, slvl, base, cnt, target))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x5DA8F0)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    sgpt = machine.alloc(0xC00)
    machine.w32(SGPT_ADDR, sgpt)
    state = {"target": 0, "call": None}

    def h_get_target(e):
        state["call"] = (e.arg(0), e.arg(1))
        return state["target"]

    machine.hook(GET_TARGET, h_get_target, 2)

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for game, unit, sid, slvl, base, cnt, target in cases:
        machine.w32(sgpt + SKILLS_BASE_OFF, base)
        machine.w32(sgpt + SKILLS_COUNT_OFF, cnt)
        state["target"] = target
        state["call"] = None
        eax = machine.call(FUNC, sid & 0xFFFFFFFF, slvl, ecx=game, edx=unit, limit=CALL_LIMIT)
        actuals.append((eax & 0xFFFFFFFF, state["call"]))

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
