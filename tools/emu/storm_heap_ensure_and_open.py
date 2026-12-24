#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_00412710: Ensure Storm heap initialized, then open heap block stream via FUN_00411670.

    cd tools/emu && .venv/bin/python storm_heap_ensure_and_open.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 00412710
"""

import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EBX, UC_X86_REG_ESI

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x00412710
INIT_FN = 0x00411CD0
ERR_FN = 0x004117A0
OPEN_FN = 0x00411670
INIT_FLAG_ADDR = 0x007788D0
ERR_STR = 0x006CED38
ERR_CODE = 0x8510007D
CALL_LIMIT = 20000

CLAIMS = (
    "always_call_init",
    "skip_recheck_after_init",
    "wrong_error_code_esi",
    "wrong_error_arg",
    "swap_esi_ebx_args",
    "ignore_open_return",
)


def model(init_flag, init_sets_flag, filename, line, open_ret, defect=None):
    events = []
    ready = init_flag != 0
    if not ready or defect == "always_call_init":
        events.append(("init",))
        if init_sets_flag:
            ready = True
    if not ready and defect != "skip_recheck_after_init":
        code = 0x8510007C if defect == "wrong_error_code_esi" else ERR_CODE
        arg1 = 0 if defect == "wrong_error_arg" else 0xFFFFFFFF
        events.append(("err", code, ERR_STR, arg1))
        return (0, tuple(events))
    s_arg, b_arg = (line, filename) if defect == "swap_esi_ebx_args" else (filename, line)
    events.append(("open", s_arg, b_arg))
    ret = 0 if defect == "ignore_open_return" else (open_ret & 0xFFFFFFFF)
    return (ret, tuple(events))


def fixed_cases():
    return [
        # already initialized
        (1, False, 0x100000, 0xF5, 0x12345678),
        # not initialized, init succeeds
        (0, True, 0x200000, 0x42, 0x9ABCDEF0),
        # not initialized, init fails
        (0, False, 0x300000, 0x10, 0x55555555),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    for _ in range(count):
        init_f = rng.choice([0, 1])
        sets = rng.choice([False, True])
        cases.append((
            init_f,
            sets,
            rng.getrandbits(32),
            rng.getrandbits(32),
            rng.getrandbits(32),
        ))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x412710)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    state = {"sets": False, "open_ret": 0, "events": []}

    def h_init(e):
        state["events"].append(("init",))
        if state["sets"]:
            e.w32(INIT_FLAG_ADDR, 1)
        return 0

    def h_err(e):
        esi = e.mu.reg_read(UC_X86_REG_ESI)
        state["events"].append(("err", esi, e.arg(0), e.arg(1)))
        return 0

    def h_open(e):
        esi = e.mu.reg_read(UC_X86_REG_ESI)
        ebx = e.mu.reg_read(UC_X86_REG_EBX)
        state["events"].append(("open", esi, ebx))
        return state["open_ret"]

    machine.hook(INIT_FN, h_init, 0)
    machine.hook(ERR_FN, h_err, 2)
    machine.hook(OPEN_FN, h_open, 0)

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for init_f, sets, fn, ln, oret in cases:
        state["sets"] = sets
        state["open_ret"] = oret
        state["events"] = []
        machine.w32(INIT_FLAG_ADDR, init_f)
        eax = machine.call(FUNC, fn, ln, limit=CALL_LIMIT)
        actuals.append((eax & 0xFFFFFFFF, tuple(state["events"])))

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
