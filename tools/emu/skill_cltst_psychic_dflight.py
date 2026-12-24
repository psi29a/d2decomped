#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_004f2010: Client skill target test (cltst 5: Psychic Hammer, Dragon Flight).

    cd tools/emu && .venv/bin/python skill_cltst_psychic_dflight.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 004f2010
"""

import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x004F2010
FN_GET_TARGET = 0x004648F0
FN_GET_ROOM = 0x00620BB0
FN_IS_TOWN = 0x0061AB00
FN_CAN_HIT = 0x00465C60
CALL_LIMIT = 20000

CLAIMS = (
    "always_return_zero",
    "allow_unit_in_town",
    "allow_target_in_town",
    "allow_target_type2",
    "reject_target_type1",
    "invert_final_check",
)


def fixed_cases():
    return [
        (False, 0, 0, 0, 1),
        (True, 1, 0, 0, 1),
        (True, 0, 1, 0, 1),
        (True, 0, 0, 2, 1),
        (True, 0, 0, 0, 0),
        (True, 0, 0, 0, 1),
        (True, 0, 0, 1, 5),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    return [
        (
            rng.random() < 0.85,
            rng.choice((0, 0, 1)),
            rng.choice((0, 0, 1)),
            rng.choice((0, 1, 2, 3)),
            rng.choice((0, 1, 2, 0x10)),
        )
        for _ in range(count)
    ]


def model(has_target, unit_town, target_town, target_type, can_hit, defect=None):
    if defect == "always_return_zero":
        return 0
    if not has_target:
        return 0
    if defect != "allow_unit_in_town" and unit_town != 0:
        return 0
    if defect != "allow_target_in_town" and target_town != 0:
        return 0
    max_type = 2 if defect == "allow_target_type2" else (0 if defect == "reject_target_type1" else 1)
    if (target_type & 0xFFFFFFFF) > max_type:
        return 0
    res = 1 if can_hit != 0 else 0
    return (1 - res) if defect == "invert_final_check" else res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x4F2010)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    unit = machine.alloc(0x20)
    target = machine.alloc(0x20)
    st = {"has_target": False, "unit_town": 0, "target_town": 0, "can_hit": 0}

    def h_get_target(e):
        assert e.mu.reg_read(UC_X86_REG_ECX) == unit
        return target if st["has_target"] else 0

    def h_get_room(e):
        return 0x1001 if e.arg(0) == unit else 0x1002

    def h_is_town(e):
        return st["unit_town"] if e.arg(0) == 0x1001 else st["target_town"]

    def h_can_hit(e):
        assert e.mu.reg_read(UC_X86_REG_ECX) == unit
        assert e.mu.reg_read(UC_X86_REG_EDX) == target
        return st["can_hit"]

    machine.hook(FN_GET_TARGET, h_get_target, 0)
    machine.hook(FN_GET_ROOM, h_get_room, 1)
    machine.hook(FN_IS_TOWN, h_is_town, 1)
    machine.hook(FN_CAN_HIT, h_can_hit, 0)

    cases = fixed_cases() + gen_cases(args.count, args.seed)
    actuals = []
    for has_target, unit_town, target_town, target_type, can_hit in cases:
        st.update(has_target=has_target, unit_town=unit_town, target_town=target_town, can_hit=can_hit)
        machine.w32(target, target_type)
        eax = machine.call(FUNC, 0, ecx=unit, limit=CALL_LIMIT)
        actuals.append(eax & 0xFFFFFFFF)

    for idx, (c, act) in enumerate(zip(cases, actuals, strict=True)):
        exp = model(*c)
        assert act == exp, f"case {idx} mismatch: actual={act} expected={exp}"

    print(f"OK: {len(cases)} cases")
    if args.mutation_check:
        for defect in CLAIMS:
            caught = any(
                act != model(*c, defect=defect)
                for c, act in zip(cases, actuals, strict=True)
            )
            assert caught, f"mutation not caught: {defect}"
        print(f"MUTATION-CHECK OK: {len(CLAIMS)}/{len(CLAIMS)} caught")


if __name__ == "__main__":
    main()
