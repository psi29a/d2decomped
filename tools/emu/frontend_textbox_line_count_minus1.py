#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_004fbd20: Count linked lines minus one in a type-4 frontend text box.

    cd tools/emu && .venv/bin/python frontend_textbox_line_count_minus1.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 004fbd20
"""

import argparse
import hashlib
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x004FBD20
ASSERT_CALLER = 0x00408090
ASSERT_LOG = 0x00408A60
FATAL_EXIT = 0x00681E09
CALL_LIMIT = 20000

CLAIMS = (
    "wrong_null_assert_line",
    "wrong_type_assert_line",
    "accept_type_5",
    "count_all_nodes",
    "empty_returns_minus1",
    "cap_at_one",
)


def model(present, box_type, n_lines, defect=None):
    if not present:
        return ("fatal", 0x30A if defect == "wrong_null_assert_line" else 0x309)
    want_type = 5 if defect == "accept_type_5" else 4
    if box_type != want_type:
        return ("fatal", 0x309 if defect == "wrong_type_assert_line" else 0x30A)
    if n_lines == 0:
        return ("ret", 0xFFFFFFFF if defect == "empty_returns_minus1" else 0)
    if defect == "count_all_nodes":
        return ("ret", n_lines)
    res = n_lines - 1
    if defect == "cap_at_one":
        res = min(res, 1)
    return ("ret", res)


def fixed_cases():
    return [
        (False, 4, 0),
        (True, 5, 2),
        (True, 4, 0),
        (True, 4, 1),
        (True, 4, 2),
        (True, 4, 5),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    for _ in range(count):
        present = rng.random() > 0.15
        btype = 4 if rng.random() < 0.8 else rng.choice((0, 3, 5, 11))
        cases.append((present, btype, rng.randint(0, 8)))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x4FBD20)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    box = machine.alloc(0x60)
    box_view = machine.view("textbox", box)
    nodes = [machine.alloc(0x24) for _ in range(12)]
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
    for present, box_type, n_lines in cases:
        box_view.type = box_type
        for i in range(n_lines):
            machine.view("textbox_line", nodes[i]).next = nodes[i + 1] if i + 1 < n_lines else 0
        box_view.first_line = nodes[0] if n_lines > 0 else 0
        fatal_info["hit"] = False
        fatal_info["line"] = None
        ret = machine.call(FUNC, ecx=(box if present else 0), limit=CALL_LIMIT)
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
