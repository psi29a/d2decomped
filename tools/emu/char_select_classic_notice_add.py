#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_0043a5d0: Add classic/non-expansion notice line to character select list.

    cd tools/emu && .venv/bin/python char_select_classic_notice_add.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 0043a5d0
"""

import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x0043A5D0
STR_LOOKUP = 0x00524A30
LINE_ADD = 0x0043A460
G_MODE = 0x007795EC
G_COUNT = 0x00779DC4
G_SAVED_COUNT = 0x0070CC04
CALL_LIMIT = 20000

CLAIMS = (
    "wrong_first_string_id",
    "invert_mode_1_branch",
    "treat_nonzero_as_mode_1",
    "skip_saved_count_copy",
    "wrong_line_add_flag",
    "wrong_line_add_colour",
)


def model(mode, count_val, s1_ptr, s2_ptr, add_ret, defect=None):
    id1 = 0x1418 if defect == "wrong_first_string_id" else 0x1419
    if defect == "invert_mode_1_branch":
        id2 = 0x141A if mode == 1 else 0x141B
    elif defect == "treat_nonzero_as_mode_1":
        id2 = 0x141B if mode != 0 else 0x141A
    else:
        id2 = 0x141B if mode == 1 else 0x141A
    flag = 0 if defect == "wrong_line_add_flag" else 1
    col = 0x0D if defect == "wrong_line_add_colour" else 0x0C
    saved = 0xDEADBEEF if defect == "skip_saved_count_copy" else count_val
    events = (
        ("str", id1),
        ("str", id2),
        ("add", s1_ptr, s2_ptr, flag, col),
    )
    return (add_ret, saved, events)


def fixed_cases():
    return [
        (0, 0, 0x1001, 0x2001, 1),
        (1, 3, 0x1002, 0x2002, 2),
        (2, 7, 0x1003, 0x2003, 0),
        (0xFFFFFFFF, 12, 0x1004, 0x2004, 9),
        (1, 0x55, 0x1005, 0x2005, 0x77),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    for _ in range(count):
        cases.append((
            rng.choice((0, 1, 2, rng.getrandbits(32))),
            rng.getrandbits(32),
            rng.getrandbits(32),
            rng.getrandbits(32),
            rng.getrandbits(32),
        ))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x43A5D0)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    state = {"events": [], "strs": [], "add_ret": 0}

    def on_str(e):
        state["events"].append(("str", e.mu.reg_read(UC_X86_REG_ECX)))
        return state["strs"].pop(0)

    def on_add(e):
        state["events"].append(("add", e.arg(0), e.arg(1), e.arg(2), e.arg(3)))
        return state["add_ret"]

    machine.hook(STR_LOOKUP, on_str, 0)
    machine.hook(LINE_ADD, on_add, 4)

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for mode, count_val, s1_ptr, s2_ptr, add_ret in cases:
        machine.w32(G_MODE, mode)
        machine.w32(G_COUNT, count_val)
        machine.w32(G_SAVED_COUNT, 0xDEADBEEF)
        state["events"].clear()
        state["strs"] = [s1_ptr, s2_ptr]
        state["add_ret"] = add_ret
        eax = machine.call(FUNC, limit=CALL_LIMIT)
        actuals.append((eax & 0xFFFFFFFF, machine.r32(G_SAVED_COUNT), tuple(state["events"])))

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
