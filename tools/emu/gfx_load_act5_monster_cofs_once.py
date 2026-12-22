#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_004a30c0: One-shot loader for monster COF ids 0x219, 0x21a, 0x21b.

    cd tools/emu && .venv/bin/python gfx_load_act5_monster_cofs_once.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 004a30c0
"""

import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x004A30C0
G_LOADED_FLAG = 0x007C025E
LOAD_COFS = 0x0046F870
CALL_LIMIT = 20000

CLAIMS = (
    "skip_loaded_guard",
    "skip_set_loaded_flag",
    "drop_first_id",
    "drop_third_id",
    "wrong_second_id",
    "nonzero_edx_arg",
)


def model(init_flag, defect=None):
    if init_flag != 0 and defect != "skip_loaded_guard":
        return (init_flag & 0xFF, ())
    new_flag = (init_flag & 0xFF) if defect == "skip_set_loaded_flag" else 1
    ids = [0x219, 0x21A, 0x21B]
    if defect == "drop_first_id":
        ids = [0x21A, 0x21B]
    elif defect == "drop_third_id":
        ids = [0x219, 0x21A]
    elif defect == "wrong_second_id":
        ids = [0x219, 0x21C, 0x21B]
    edx = 1 if defect == "nonzero_edx_arg" else 0
    return (new_flag, tuple((i, edx) for i in ids))


def fixed_cases():
    return [0, 1, 2, 0xFF]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    for _ in range(count):
        cases.append(0 if rng.randrange(2) == 0 else rng.randint(1, 255))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x4A30C0)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    state = {"events": []}

    def on_load(e):
        state["events"].append((
            e.mu.reg_read(UC_X86_REG_ECX) & 0xFFFFFFFF,
            e.mu.reg_read(UC_X86_REG_EDX) & 0xFFFFFFFF,
        ))
        return 0

    machine.hook(LOAD_COFS, on_load, 0)

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for init_flag in cases:
        machine.mu.mem_write(G_LOADED_FLAG, bytes([init_flag & 0xFF]))
        state["events"].clear()
        machine.call(FUNC, limit=CALL_LIMIT)
        new_flag = machine.mu.mem_read(G_LOADED_FLAG, 1)[0]
        actuals.append((new_flag, tuple(state["events"])))

    for idx, (c, act) in enumerate(zip(cases, actuals, strict=True)):
        exp = model(c)
        assert act == exp, f"case {idx} mismatch: actual={act} expected={exp}"

    if args.mutation_check:
        for defect in CLAIMS:
            caught = any(
                act != model(c, defect=defect)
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
