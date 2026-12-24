#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_004fb950: Validate textbox widget (non-null, type 4) and return [ECX+0x58] top-row index (+0x54 is line count).

    cd tools/emu && .venv/bin/python textbox_line_count_58_get.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 004fb950
"""

import argparse
import hashlib
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x004FB950
ASSERT_CALLER = 0x00408090
ASSERT_FAIL = 0x00408A60
EXIT_PROC = 0x00681E09
ERR_TAG = 0x006CC837
CALL_LIMIT = 20000

CLAIMS = (
    "skip_null_check",
    "wrong_null_line",
    "wrong_type_tag",
    "wrong_type_line",
    "wrong_field_offset",
    "return_zero_on_valid",
)


def model(has_box, box_type, val54, val58, defect=None):
    if not has_box and defect != "skip_null_check":
        line = 0x24B if defect == "wrong_null_line" else 0x24A
        return (None, (("assert", ERR_TAG, 0x1234, line), ("exit", 0xFFFFFFFF)))
    want = 5 if defect == "wrong_type_tag" else 4
    if box_type != want:
        line = 0x24A if defect == "wrong_type_line" else 0x24B
        return (None, (("assert", ERR_TAG, 0x1234, line), ("exit", 0xFFFFFFFF)))
    if defect == "return_zero_on_valid":
        return (0, ())
    out = val54 if defect == "wrong_field_offset" else val58
    return (out & 0xFFFFFFFF, ())


def fixed_cases():
    return [
        (False, 4, 10, 20),
        (True, 3, 10, 20),
        (True, 5, 10, 20),
        (True, 4, 15, 30),
        (True, 4, 99, 0),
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
        ))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x4FB950)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    box = machine.alloc(0x80)
    state = {"events": [], "exited": False}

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

    machine.hook(ASSERT_CALLER, on_caller, 0)
    machine.hook(ASSERT_FAIL, on_assert, 0)
    machine.hook(EXIT_PROC, on_exit, 0)

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for has_box, box_type, val54, val58 in cases:
        machine.w32(box, box_type)
        machine.w32(box + 0x54, val54)
        machine.w32(box + 0x58, val58)
        state["events"].clear()
        state["exited"] = False
        eax = machine.call(FUNC, ecx=(box if has_box else 0), limit=CALL_LIMIT)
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
