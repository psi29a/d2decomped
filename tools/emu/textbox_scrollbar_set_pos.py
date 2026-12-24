#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_004fc660: Validate textbox widget (non-null, type 4) and tail-call scrollbar_set_pos.

    cd tools/emu && .venv/bin/python textbox_scrollbar_set_pos.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 004fc660
"""

import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x004FC660
ASSERT_CALLER = 0x00408090
ASSERT_FAIL = 0x00408A60
EXIT_PROC = 0x00681E09
SCROLLBAR_SET = 0x00507F60
ERR_TAG = 0x006CC837
CALL_LIMIT = 20000

CLAIMS = (
    "skip_null_check",
    "wrong_null_assert_line",
    "wrong_type_tag",
    "wrong_type_assert_line",
    "wrong_scrollbar_offset",
    "pass_zero_pos_edx",
)


def model(has_box, box_type, sb_8c, sb_90, pos, sb_ret, defect=None):
    if not has_box and defect != "skip_null_check":
        line = 0x597 if defect == "wrong_null_assert_line" else 0x596
        return (None, (("assert", ERR_TAG, 0x1234, line), ("exit", 0xFFFFFFFF)))
    want_type = 5 if defect == "wrong_type_tag" else 4
    if box_type != want_type:
        line = 0x596 if defect == "wrong_type_assert_line" else 0x597
        return (None, (("assert", ERR_TAG, 0x1234, line), ("exit", 0xFFFFFFFF)))
    sb = sb_8c if defect == "wrong_scrollbar_offset" else sb_90
    p = 0 if defect == "pass_zero_pos_edx" else pos
    return (sb_ret, (("set_pos", sb, p),))


def fixed_cases():
    return [
        (False, 4, 0x1111, 0x2222, 10, 0xAA),
        (True, 3, 0x1111, 0x2222, 10, 0xBB),
        (True, 5, 0x1111, 0x2222, 10, 0xCC),
        (True, 4, 0x1111, 0x2222, 15, 0xDD),
        (True, 4, 0x3333, 0x4444, 0, 0xEE),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    for _ in range(count):
        cases.append((
            rng.choice((False, True, True)),
            rng.choice((0, 3, 4, 4, 5)),
            rng.getrandbits(32),
            rng.getrandbits(32),
            rng.randint(0, 500),
            rng.getrandbits(32),
        ))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x4FC660)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    box = machine.alloc(0xA0)
    state = {"events": [], "sb_ret": 0, "exited": False}

    def on_caller(_e):
        return 0x1234

    def on_assert(e):
        state["events"].append(("assert", e.arg(0), e.arg(1), e.arg(2)))
        return 0

    def on_exit(e):
        state["events"].append(("exit", e.arg(0)))
        state["exited"] = True
        e.mu.emu_stop()
        return 0

    def on_set_pos(e):
        state["events"].append((
            "set_pos",
            e.mu.reg_read(UC_X86_REG_ECX),
            e.mu.reg_read(UC_X86_REG_EDX),
        ))
        return state["sb_ret"]

    machine.hook(ASSERT_CALLER, on_caller, 0)
    machine.hook(ASSERT_FAIL, on_assert, 0)
    machine.hook(EXIT_PROC, on_exit, 0)
    machine.hook(SCROLLBAR_SET, on_set_pos, 0)

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for c in cases:
        has_box, btype, sb_8c, sb_90, pos, sb_ret = c
        machine.w32(box, btype)
        machine.w32(box + 0x8C, sb_8c)
        machine.w32(box + 0x90, sb_90)
        state["events"].clear()
        state["sb_ret"] = sb_ret
        state["exited"] = False
        eax = machine.call(FUNC, ecx=(box if has_box else 0), edx=pos, limit=CALL_LIMIT)
        ret = None if state["exited"] else (eax & 0xFFFFFFFF)
        actuals.append((ret, tuple(state["events"])))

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
