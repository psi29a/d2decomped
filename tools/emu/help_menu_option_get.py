#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_004942d0: Lazy-load the Help Menu option dword from registry when DAT_00722310 is -1.

    cd tools/emu && .venv/bin/python help_menu_option_get.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 004942d0
"""

import argparse
import hashlib
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x004942D0
DAT_OPT = 0x00722310
STR_KEY = 0x006CC8B8
STR_VAL = 0x006D6B98
REG_READ = 0x00414F10
CALL_LIMIT = 20000

CLAIMS = (
    "skip_sentinel_check",
    "always_query_reg",
    "skip_pre_zero",
    "wrong_flags_arg",
    "swap_key_val_strings",
    "return_stale_minus_one",
)


def model(init_val, reg_present, reg_val, defect=None):
    init_u32 = init_val & 0xFFFFFFFF
    is_sentinel = init_u32 == 0xFFFFFFFF
    if defect == "always_query_reg":
        should_query = True
    elif defect == "skip_sentinel_check":
        should_query = False
    else:
        should_query = is_sentinel
    if not should_query:
        return (init_u32, init_u32, ())
    pre_val = init_u32 if defect == "skip_pre_zero" else 0
    k_str = STR_VAL if defect == "swap_key_val_strings" else STR_KEY
    v_str = STR_KEY if defect == "swap_key_val_strings" else STR_VAL
    flags = 0 if defect == "wrong_flags_arg" else 1
    ev = (("reg", k_str, v_str, flags, DAT_OPT, pre_val),)
    final_val = (reg_val & 0xFFFFFFFF) if reg_present else pre_val
    ret_val = 0xFFFFFFFF if defect == "return_stale_minus_one" else final_val
    return (ret_val, final_val, ev)


def fixed_cases():
    return [
        (0xFFFFFFFF, False, 0),
        (0xFFFFFFFF, True, 1),
        (0xFFFFFFFF, True, 0x12345678),
        (0, True, 1),
        (1, True, 0),
        (0xFFFFFFFE, True, 7),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    for _ in range(count):
        init_val = rng.choice((0xFFFFFFFF, 0xFFFFFFFF, 0, 1, rng.getrandbits(32)))
        cases.append((init_val, rng.choice((False, True)), rng.getrandbits(32)))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x4942D0)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    state = {"events": [], "present": False, "reg_val": 0}

    def on_reg(e):
        out_ptr = e.arg(3)
        pre = e.r32(out_ptr)
        state["events"].append(("reg", e.arg(0), e.arg(1), e.arg(2), out_ptr, pre))
        if state["present"]:
            e.w32(out_ptr, state["reg_val"])
            return 1
        return 0

    machine.hook(REG_READ, on_reg, 4)

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for init_val, present, reg_val in cases:
        machine.w32(DAT_OPT, init_val)
        state["events"].clear()
        state["present"] = present
        state["reg_val"] = reg_val
        ret = machine.call(FUNC, limit=CALL_LIMIT) & 0xFFFFFFFF
        actuals.append((ret, machine.r32(DAT_OPT), tuple(state["events"])))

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
