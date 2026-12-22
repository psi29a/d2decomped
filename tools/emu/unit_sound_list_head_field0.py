#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_004ca990: Read first dword of unit sound-list head ([unit+0x78]), asserting line 0xc63 on null unit.

    cd tools/emu && .venv/bin/python unit_sound_list_head_field0.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 004ca990
"""

import argparse
import hashlib
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x004CA990
ASSERT_CALLER = 0x00408090
ASSERT_LOG = 0x00408A60
EXIT_FN = 0x00681E09
ASSERT_STR = 0x006CC837
ASSERT_LINE = 0xC63
CALL_LIMIT = 20000

CLAIMS = (
    "wrong_assert_line",
    "wrong_exit_code",
    "no_null_unit_assert",
    "wrong_list_offset",
    "return_node_ptr",
    "wrong_empty_return",
)


def model(has_unit, has_node, node_val, alt_val, node_addr, defect=None):
    if not has_unit:
        if defect == "no_null_unit_assert":
            return ("ret", 0)
        line = ASSERT_LINE + 1 if defect == "wrong_assert_line" else ASSERT_LINE
        code = 0 if defect == "wrong_exit_code" else 0xFFFFFFFF
        return ("assert", ASSERT_STR, 0xCAFE0001, line, code)
    if defect == "wrong_list_offset":
        return ("ret", alt_val & 0xFFFFFFFF)
    if not has_node:
        return ("ret", 1 if defect == "wrong_empty_return" else 0)
    if defect == "return_node_ptr":
        return ("ret", node_addr & 0xFFFFFFFF)
    return ("ret", node_val & 0xFFFFFFFF)


def fixed_cases():
    return [
        (False, False, 0, 0),
        (True, False, 0, 0x11111111),
        (True, True, 0, 0x22222222),
        (True, True, 0x12345678, 0x33333333),
        (True, True, 0xFFFFFFFF, 0x44444444),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    for _ in range(count):
        has_unit = rng.choice((False, True, True, True))
        has_node = rng.choice((False, True, True))
        cases.append((has_unit, has_node, rng.getrandbits(32), rng.getrandbits(32)))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x4CA990)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    unit = machine.alloc(0x100)
    node = machine.alloc(0x20)
    alt_node = machine.alloc(0x20)
    state = {"log": None, "exit": None}

    def h_caller(e):
        return 0xCAFE0001

    def h_log(e):
        state["log"] = (e.arg(0), e.arg(1), e.arg(2))
        return 0

    def h_exit(e):
        state["exit"] = e.arg(0)
        e.mu.emu_stop()
        return 0

    machine.hook(ASSERT_CALLER, h_caller, 0)
    machine.hook(ASSERT_LOG, h_log, 0)
    machine.hook(EXIT_FN, h_exit, 0)

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for has_unit, has_node, node_val, alt_val in cases:
        machine.w32(node, node_val)
        machine.w32(alt_node, alt_val)
        machine.w32(unit + 0x74, alt_node)
        machine.w32(unit + 0x78, node if has_node else 0)
        state["log"] = None
        state["exit"] = None
        eax = machine.call(FUNC, ecx=(unit if has_unit else 0), limit=CALL_LIMIT)
        if state["exit"] is not None:
            actuals.append(("assert", *state["log"], state["exit"]))
        else:
            actuals.append(("ret", eax & 0xFFFFFFFF))

    for idx, (c, act) in enumerate(zip(cases, actuals, strict=True)):
        exp = model(*c, node)
        assert act == exp, f"case {idx} mismatch: actual={act} expected={exp}"

    if args.mutation_check:
        for defect in CLAIMS:
            caught = any(
                act != model(*c, node, defect=defect)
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
