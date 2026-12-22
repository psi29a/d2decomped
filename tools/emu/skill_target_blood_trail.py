#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_004c7cb0: Skill target check setting unit flag 0x40 and spawning 5-blood trail.

    cd tools/emu && .venv/bin/python skill_target_blood_trail.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 004c7cb0
"""

import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x004C7CB0
UNIT_TARGET_CHECKED = 0x004648F0
MONSTER_BLOOD_TRAIL = 0x004AF890
CALL_LIMIT = 20000

CLAIMS = (
    "skip_null_target_guard",
    "skip_flag_or",
    "overwrite_flag_instead_of_or",
    "wrong_blood_count",
    "wrong_blood_flag",
    "return_zero_on_success",
)


def model(has_unit, init_flags, target_ptr, unit_addr, defect=None):
    u = unit_addr if has_unit else 0
    events = [("target", u)]
    if target_ptr == 0 and defect != "skip_null_target_guard":
        return (0, init_flags, tuple(events))
    if has_unit:
        if defect == "skip_flag_or":
            new_flags = init_flags
        elif defect == "overwrite_flag_instead_of_or":
            new_flags = 0x40
        else:
            new_flags = (init_flags | 0x40) & 0xFFFFFFFF
    else:
        new_flags = init_flags
    cnt = 4 if defect == "wrong_blood_count" else 5
    bflag = 1 if defect == "wrong_blood_flag" else 0
    events.append(("blood", target_ptr, cnt, bflag))
    ret = 0 if defect == "return_zero_on_success" else 1
    return (ret, new_flags, tuple(events))


def fixed_cases():
    return [
        (True, 0x00000000, 0),
        (True, 0x00000003, 0x1000),
        (False, 0x00000005, 0x2000),
        (True, 0xFFFFFF00, 0x3000),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    for _ in range(count):
        cases.append((
            rng.choice((False, True, True)),
            rng.getrandbits(32),
            0 if rng.randrange(3) == 0 else (0x1000 + rng.randrange(16) * 0x10),
        ))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x4C7CB0)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    unit = machine.alloc(0x100)
    state = {"events": [], "target_ptr": 0}

    def on_target(e):
        state["events"].append(("target", e.mu.reg_read(UC_X86_REG_ECX) & 0xFFFFFFFF))
        return state["target_ptr"]

    def on_blood(e):
        state["events"].append((
            "blood",
            e.mu.reg_read(UC_X86_REG_ECX) & 0xFFFFFFFF,
            e.mu.reg_read(UC_X86_REG_EDX) & 0xFFFFFFFF,
            e.arg(0),
        ))
        return 0

    machine.hook(UNIT_TARGET_CHECKED, on_target, 0)
    machine.hook(MONSTER_BLOOD_TRAIL, on_blood, 1)

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for has_unit, init_flags, target_ptr in cases:
        machine.w32(unit + 0xC4, init_flags & 0xFFFFFFFF)
        state["events"].clear()
        state["target_ptr"] = target_ptr
        eax = machine.call(FUNC, 0, ecx=(unit if has_unit else 0), limit=CALL_LIMIT)
        actuals.append((eax & 0xFFFFFFFF, machine.r32(unit + 0xC4), tuple(state["events"])))

    for idx, (c, act) in enumerate(zip(cases, actuals, strict=True)):
        exp = model(*c, unit)
        assert act == exp, f"case {idx} mismatch: actual={act} expected={exp}"

    if args.mutation_check:
        for defect in CLAIMS:
            caught = any(
                act != model(*c, unit, defect=defect)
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
