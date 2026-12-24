#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_005085c0: Return 1 when active popup list (type 0xb) has both open flag masks set.

    cd tools/emu && .venv/bin/python popup_list_is_open.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 005085c0
"""

import argparse
import hashlib
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x005085C0
DAT_POPUP = 0x0087E974
DAT_MASK_A = 0x006CE270
DAT_MASK_B = 0x006CE268
ASSERT_CALLER = 0x00408090
ASSERT_LOG = 0x00408A60
FATAL_EXIT = 0x00681E09
CALL_LIMIT = 20000

CLAIMS = (
    "null_returns_one",
    "skip_type_assert",
    "wrong_assert_line",
    "skip_mask_a",
    "skip_mask_b",
    "or_instead_of_and",
)


def model(present, ctrl_type, flags, mask_a, mask_b, defect=None):
    if not present:
        return ("ret", 1 if defect == "null_returns_one" else 0)
    if ctrl_type != 0xB and defect != "skip_type_assert":
        line = 0x63 if defect == "wrong_assert_line" else 0x62
        return ("fatal", line)
    a_ok = True if defect == "skip_mask_a" else bool(flags & mask_a)
    b_ok = True if defect == "skip_mask_b" else bool(flags & mask_b)
    ok = (a_ok or b_ok) if defect == "or_instead_of_and" else (a_ok and b_ok)
    return ("ret", 1 if ok else 0)


def fixed_cases():
    return [
        (False, 0xB, 5, 4, 1),
        (True, 0xA, 5, 4, 1),
        (True, 0xB, 0, 4, 1),
        (True, 0xB, 4, 4, 1),
        (True, 0xB, 1, 4, 1),
        (True, 0xB, 5, 4, 1),
        (True, 0xB, 0xFF, 0x10, 0x20),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    for _ in range(count):
        present = rng.choice((True, True, True, False))
        ctype = 0xB if rng.random() < 0.8 else rng.choice((0, 4, 0xA, 0xC))
        cases.append((
            present,
            ctype,
            rng.randint(0, 0xFF),
            rng.choice((1, 4, 8, 0x10)),
            rng.choice((1, 2, 4, 0x20)),
        ))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x5085C0)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    ctrl = machine.alloc(0x20)
    fatal_info = {"hit": False, "line": None}

    def h_assert_caller(e):
        fatal_info["line"] = e.arg(0)
        return 0x1234

    def h_assert_log(e):
        return 0

    def h_fatal(e):
        fatal_info["hit"] = True
        e.mu.emu_stop()
        return 0

    machine.hook(ASSERT_CALLER, h_assert_caller, 0)
    machine.hook(ASSERT_LOG, h_assert_log, 0)
    machine.hook(FATAL_EXIT, h_fatal, 0)

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for present, ctrl_type, flags, mask_a, mask_b in cases:
        machine.w32(DAT_MASK_A, mask_a)
        machine.w32(DAT_MASK_B, mask_b)
        machine.w32(ctrl, ctrl_type)
        machine.w32(ctrl + 8, flags)
        machine.w32(DAT_POPUP, ctrl if present else 0)
        fatal_info["hit"] = False
        fatal_info["line"] = None
        ret = machine.call(FUNC, limit=CALL_LIMIT)
        if fatal_info["hit"]:
            actuals.append(("fatal", fatal_info["line"]))
        else:
            actuals.append(("ret", ret))

    for idx, (c, act) in enumerate(zip(cases, actuals, strict=True)):
        exp = model(*c)
        assert act == exp, f"case {idx} mismatch: actual={act} expected={exp}"

    if args.mutation_check:
        for defect in CLAIMS:
            caught = any(act != model(*c, defect=defect) for c, act in zip(cases, actuals, strict=True))
            assert caught, f"mutation not caught: {defect}"

    print(
        f"OK: {len(cases)} cases, {len(CLAIMS)} mutations"
        if args.mutation_check
        else f"OK: {len(cases)} cases"
    )


if __name__ == "__main__":
    main()
