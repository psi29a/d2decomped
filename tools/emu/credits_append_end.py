#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_00430c80: Append 50 blank lines and "The End" to credits text list and store finalize return.

    cd tools/emu && .venv/bin/python credits_append_end.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 00430c80
"""

import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x00430C80
TEXTLIST_ADD_NARROW = 0x004FCF80
TEXTLIST_FINALIZE = 0x004FB950
G_LIST = 0x00779964
G_RESULT = 0x0077996C
STR_EMPTY = 0x006CC837
STR_THE_END = 0x006D41DC
CALL_LIMIT = 50000

CLAIMS = (
    "loop_49_blanks",
    "loop_51_blanks",
    "skip_the_end",
    "wrong_blank_ptr",
    "skip_finalize_call",
    "skip_store_result",
)


def model(list_ptr, init_res, fin_ret, defect=None):
    lp = list_ptr & 0xFFFFFFFF
    n_blank = 49 if defect == "loop_49_blanks" else (51 if defect == "loop_51_blanks" else 50)
    blank_ptr = STR_THE_END if defect == "wrong_blank_ptr" else STR_EMPTY
    events = [("add", lp, blank_ptr)] * n_blank
    if defect != "skip_the_end":
        events.append(("add", lp, STR_THE_END))
    if defect != "skip_finalize_call":
        events.append(("fin", lp))
    stored = (init_res & 0xFFFFFFFF) if defect == "skip_store_result" else (fin_ret & 0xFFFFFFFF)
    return (stored, tuple(events))


def fixed_cases():
    return [
        (0x11223344, 0xAAAAAAAA, 0x55667788),
        (0x55667788, 0, 0x12345678),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    for _ in range(count):
        cases.append((rng.getrandbits(32), rng.getrandbits(32), rng.getrandbits(32)))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=20)
    ap.add_argument("--seed", type=int, default=0x430C80)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    state = {"events": [], "fin_ret": 0}

    def h_add(e):
        state["events"].append((
            "add",
            e.mu.reg_read(UC_X86_REG_ECX) & 0xFFFFFFFF,
            e.mu.reg_read(UC_X86_REG_EDX) & 0xFFFFFFFF,
        ))
        return 0

    def h_fin(e):
        state["events"].append(("fin", e.mu.reg_read(UC_X86_REG_ECX) & 0xFFFFFFFF))
        return state["fin_ret"]

    machine.hook(TEXTLIST_ADD_NARROW, h_add, 0)
    machine.hook(TEXTLIST_FINALIZE, h_fin, 0)

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for list_ptr, init_res, fin_ret in cases:
        machine.w32(G_LIST, list_ptr)
        machine.w32(G_RESULT, init_res)
        state["events"].clear()
        state["fin_ret"] = fin_ret
        machine.call(FUNC, limit=CALL_LIMIT)
        actuals.append((machine.r32(G_RESULT), tuple(state["events"])))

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
