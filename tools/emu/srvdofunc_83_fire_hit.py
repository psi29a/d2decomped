#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_005caf30: Fire Hit srvdofunc 83 — resolve target and run hit/damage/skill helpers.

    cd tools/emu && .venv/bin/python srvdofunc_83_fire_hit.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 005caf30
"""

import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x005CAF30
GET_TARGET = 0x00553540
STEP_A = 0x0057D4F0
STEP_B = 0x0057C9F0
STEP_C = 0x0056F640
CALL_LIMIT = 20000

CLAIMS = (
    "run_when_target_null",
    "skip_step_a",
    "wrong_step_a_flag",
    "skip_step_b",
    "swap_skill_args",
    "wrong_step_c_flag",
)


def model(game, unit, skill_id, skill_lvl, target, defect=None):
    events = [("get_target", game, unit)]
    if target == 0 and defect != "run_when_target_null":
        return tuple(events)
    if defect != "skip_step_a":
        flag_a = 1 if defect == "wrong_step_a_flag" else 0
        events.append(("step_a", game, unit, target, flag_a))
    if defect != "skip_step_b":
        events.append(("step_b", game, unit, target))
    a0, a1 = (skill_lvl, skill_id) if defect == "swap_skill_args" else (skill_id, skill_lvl)
    flag_c = 1 if defect == "wrong_step_c_flag" else 0
    events.append(("step_c", game, unit, a0, a1, flag_c))
    return tuple(events)


def fixed_cases():
    return [
        (0x1000, 0x2000, 10, 5, 0),
        (0x1000, 0x2000, 10, 5, 0x3000),
        (0xAAAA, 0xBBBB, 83, 12, 0xCCCC),
        (0xAAAA, 0xBBBB, 1, 20, 0),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    for _ in range(count):
        game = rng.randint(0x1000, 0xFFFF0000)
        unit = rng.randint(0x1000, 0xFFFF0000)
        skill_id = rng.randint(0, 500)
        skill_lvl = rng.randint(1, 30)
        target = 0 if rng.choice((True, False, False)) else rng.randint(0x1000, 0xFFFF0000)
        cases.append((game, unit, skill_id, skill_lvl, target))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x5CAF30)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    state = {"target": 0, "events": []}

    def hook_get_target(e):
        state["events"].append(("get_target", e.arg(0), e.arg(1)))
        return state["target"]

    def hook_step_a(e):
        ecx = e.mu.reg_read(UC_X86_REG_ECX)
        edx = e.mu.reg_read(UC_X86_REG_EDX)
        state["events"].append(("step_a", ecx, edx, e.arg(0), e.arg(1)))
        return 0

    def hook_step_b(e):
        ecx = e.mu.reg_read(UC_X86_REG_ECX)
        edx = e.mu.reg_read(UC_X86_REG_EDX)
        state["events"].append(("step_b", ecx, edx, e.arg(0)))
        return 0

    def hook_step_c(e):
        ecx = e.mu.reg_read(UC_X86_REG_ECX)
        edx = e.mu.reg_read(UC_X86_REG_EDX)
        state["events"].append(("step_c", ecx, edx, e.arg(0), e.arg(1), e.arg(2)))
        return 0

    machine.hook(GET_TARGET, hook_get_target, 2)
    machine.hook(STEP_A, hook_step_a, 2)
    machine.hook(STEP_B, hook_step_b, 1)
    machine.hook(STEP_C, hook_step_c, 3)

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for game, unit, skill_id, skill_lvl, target in cases:
        state["target"] = target
        state["events"].clear()
        machine.call(FUNC, skill_id, skill_lvl, ecx=game, edx=unit, limit=CALL_LIMIT)
        actuals.append(tuple(state["events"]))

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
