#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_004fc620: Validate type-4 widget and tail-jump to scrollbar_pos(0x00507fa0).

    cd tools/emu && .venv/bin/python widget_scrollbar_pos.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 004fc620
"""

import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x004FC620
ASSERT_CALLER = 0x00408090
ASSERT_REPORT = 0x00408A60
FATAL_EXIT = 0x00681E09
SCROLLBAR_POS = 0x00507FA0
ASSERT_STR = 0x006CC837
LINE_NULL = 0x58C
LINE_TYPE = 0x58D
CALL_LIMIT = 20000

CLAIMS = (
    "wrong_null_line",
    "wrong_type_line",
    "accept_type_3",
    "wrong_exit_code",
    "pass_widget_instead_of_inner",
    "wrong_return_value",
)


def model(is_null, wtype, inner_ptr, pos_ret, caller_ret, defect=None):
    if is_null:
        line = LINE_NULL + 1 if defect == "wrong_null_line" else LINE_NULL
        code = 0 if defect == "wrong_exit_code" else 0xFFFFFFFF
        return (True, (ASSERT_STR, caller_ret, line), code, None, None)
    ok_type = (wtype in (3, 4)) if defect == "accept_type_3" else (wtype == 4)
    if not ok_type:
        line = LINE_TYPE + 1 if defect == "wrong_type_line" else LINE_TYPE
        code = 0 if defect == "wrong_exit_code" else 0xFFFFFFFF
        return (True, (ASSERT_STR, caller_ret, line), code, None, None)
    seen_ecx = 0 if defect == "pass_widget_instead_of_inner" else inner_ptr
    ret = (pos_ret ^ 1) if defect == "wrong_return_value" else pos_ret
    return (False, None, None, seen_ecx, ret)


def fixed_cases():
    return [
        (True, 4, 0x1000, 10, 0x004FC62E),
        (False, 0, 0x1000, 10, 0x004FC62E),
        (False, 3, 0x1000, 10, 0x004FC62E),
        (False, 4, 0x22334455, 0, 0x004FC62E),
        (False, 4, 0x66778899, 42, 0x004FC62E),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    for _ in range(count):
        is_null = rng.choice((False, False, False, True))
        wtype = rng.choice((0, 3, 4, 4, 5))
        cases.append((is_null, wtype, rng.getrandbits(32), rng.getrandbits(32), 0x004FC62E))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x4FC620)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    obj = machine.alloc(0xA0)
    state = {"fatal": None, "exited": False, "exit_code": None, "caller_ret": 0, "seen": None, "ret": 0}

    def on_caller(e):
        return state["caller_ret"]

    def on_report(e):
        state["fatal"] = (e.arg(0), e.arg(1), e.arg(2))
        return 0

    def on_exit(e):
        state["exited"] = True
        state["exit_code"] = e.arg(0)
        e.mu.emu_stop()
        return 0

    def on_pos(e):
        state["seen"] = e.mu.reg_read(UC_X86_REG_ECX)
        return state["ret"]

    machine.hook(ASSERT_CALLER, on_caller, 0)
    machine.hook(ASSERT_REPORT, on_report, 0)
    machine.hook(FATAL_EXIT, on_exit, 0)
    machine.hook(SCROLLBAR_POS, on_pos, 0)

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for is_null, wtype, inner_ptr, pos_ret, caller_ret in cases:
        machine.w32(obj, wtype)
        machine.w32(obj + 0x90, inner_ptr)
        state["fatal"] = None
        state["exited"] = False
        state["exit_code"] = None
        state["caller_ret"] = caller_ret
        state["seen"] = None
        state["ret"] = pos_ret
        eax = machine.call(FUNC, ecx=(0 if is_null else obj), limit=CALL_LIMIT)
        actuals.append((
            state["exited"],
            state["fatal"],
            state["exit_code"],
            state["seen"],
            None if state["exited"] else (eax & 0xFFFFFFFF),
        ))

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
