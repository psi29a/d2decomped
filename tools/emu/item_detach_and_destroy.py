#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_004c0ec0: Detach and optionally destroy an item unit.

    cd tools/emu && .venv/bin/python item_detach_and_destroy.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 004c0ec0
"""

import argparse
import hashlib
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x004C0EC0
FN_PLAYER_HOOK = 0x0063BEF0
FN_CHECK = 0x006280A0
FN_DETACH = 0x006277F0
FN_DESTROY = 0x006275B0
STR_ITEM_CPP = 0x006DAB78
CALL_LIMIT = 20000

CLAIMS = (
    "skip_null_item_guard",
    "invert_type_zero_check",
    "wrong_check_flags",
    "wrong_check_line",
    "skip_detach_on_arg0",
    "skip_destroy_on_arg1",
)


def model(owner, has_item, item_type, item_p60, check_ret, arg0, arg1, item_ptr, defect=None):
    events = []
    if not has_item:
        if defect == "skip_null_item_guard":
            events.append(("check", owner & 0xFFFFFFFF, 0x100, 0x96, STR_ITEM_CPP))
        return tuple(events)
    is_zero = (item_type & 0xFFFFFFFF) == 0
    if defect == "invert_type_zero_check":
        is_zero = not is_zero
    if is_zero:
        events.append(("p_hook", item_p60 & 0xFFFFFFFF))
    flags = 0x101 if defect == "wrong_check_flags" else 0x100
    line = 0x97 if defect == "wrong_check_line" else 0x96
    events.append(("check", owner & 0xFFFFFFFF, flags, line, STR_ITEM_CPP))
    do_detach = (check_ret == 0) or (arg0 != 0)
    if defect == "skip_detach_on_arg0":
        do_detach = check_ret == 0
    if do_detach:
        events.append(("detach", item_ptr, owner & 0xFFFFFFFF))
    do_destroy = arg1 != 0
    if defect == "skip_destroy_on_arg1":
        do_destroy = False
    if do_destroy:
        events.append(("destroy", item_ptr))
    return tuple(events)


def fixed_cases():
    return [
        (0x1001, False, 0, 0xAA, 1, 1, 1),
        (0x1002, True, 0, 0x11223344, 0, 0, 0),
        (0x1003, True, 4, 0x55667788, 1, 0, 0),
        (0x1004, True, 4, 0x99AABBCC, 1, 1, 0),
        (0x1005, True, 0, 0xDEADBEEF, 1, 0, 1),
        (0x1006, True, 1, 0xCAFEBABE, 0, 1, 1),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    for _ in range(count):
        cases.append((
            rng.getrandbits(32),
            rng.choice([False, True, True, True]),
            rng.choice([0, 0, 1, 4, rng.getrandbits(32)]),
            rng.getrandbits(32),
            rng.choice([0, 1]),
            rng.choice([0, 1, rng.getrandbits(32)]),
            rng.choice([0, 1, rng.getrandbits(32)]),
        ))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x4C0EC0)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    item_buf = machine.alloc(0x80)
    state = {"events": [], "check_ret": 0}

    def on_phook(e):
        state["events"].append(("p_hook", e.arg(0)))
        return 0

    def on_check(e):
        state["events"].append(("check", e.arg(0), e.arg(1), e.arg(2), e.arg(3)))
        return state["check_ret"]

    def on_detach(e):
        state["events"].append(("detach", e.arg(0), e.arg(1)))
        return 0

    def on_destroy(e):
        state["events"].append(("destroy", e.arg(0)))
        return 0

    machine.hook(FN_PLAYER_HOOK, on_phook, 1)
    machine.hook(FN_CHECK, on_check, 4)
    machine.hook(FN_DETACH, on_detach, 2)
    machine.hook(FN_DESTROY, on_destroy, 1)

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for owner, has_item, item_type, item_p60, check_ret, arg0, arg1 in cases:
        state["events"].clear()
        state["check_ret"] = check_ret
        item_ptr = item_buf if has_item else 0
        if has_item:
            machine.w32(item_buf, item_type)
            machine.w32(item_buf + 0x60, item_p60)
        machine.call(FUNC, arg0, arg1, ecx=owner, edx=item_ptr, limit=CALL_LIMIT)
        actuals.append(tuple(state["events"]))

    for idx, (c, act) in enumerate(zip(cases, actuals, strict=True)):
        exp = model(*c, item_buf)
        assert act == exp, f"case {idx} mismatch: actual={act} expected={exp}"

    if args.mutation_check:
        for defect in CLAIMS:
            caught = any(
                act != model(*c, item_buf, defect=defect)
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
