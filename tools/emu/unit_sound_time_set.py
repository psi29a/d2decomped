#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_004cab60: Validate non-null unit (EAX) and store sound_time at unit+0x7c.

    cd tools/emu && .venv/bin/python unit_sound_time_set.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 004cab60
"""

import argparse
import hashlib
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x004CAB60
ASSERT_CALLER = 0x00408090
ASSERT_FAIL = 0x00408A60
EXIT_PROC = 0x00681E09
ERR_TAG = 0x006CC837
CALL_LIMIT = 20000

CLAIMS = (
    "skip_null_check",
    "wrong_assert_line",
    "wrong_err_tag",
    "wrong_exit_code",
    "wrong_field_offset",
    "write_zero_instead",
)


def model(has_unit, old_78, old_7c, new_val, defect=None):
    old_78 &= 0xFFFFFFFF
    old_7c &= 0xFFFFFFFF
    new_val &= 0xFFFFFFFF
    if not has_unit and defect != "skip_null_check":
        line = 0xCC5 if defect == "wrong_assert_line" else 0xCC6
        tag = 0 if defect == "wrong_err_tag" else ERR_TAG
        code = 0 if defect == "wrong_exit_code" else 0xFFFFFFFF
        return (True, old_78, old_7c, (("assert", tag, 0x1234, line), ("exit", code)))
    written = 0 if defect == "write_zero_instead" else new_val
    if defect == "wrong_field_offset":
        return (False, written, old_7c, ())
    return (False, old_78, written, ())


def fixed_cases():
    return [
        (False, 0x11111111, 0x22222222, 0x33333333),
        (True, 0x11111111, 0x22222222, 0x33333333),
        (True, 0xAAAAAAAA, 0xBBBBBBBB, 0),
        (True, 0x00000001, 0x00000002, 0xFFFFFFFF),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    for _ in range(count):
        cases.append((
            rng.choice((False, True, True)),
            rng.getrandbits(32),
            rng.getrandbits(32),
            rng.getrandbits(32),
        ))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x4CAB60)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    unit = machine.alloc(0x100)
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
    for has_unit, old_78, old_7c, new_val in cases:
        machine.w32(unit + 0x78, old_78)
        machine.w32(unit + 0x7C, old_7c)
        state["events"].clear()
        state["exited"] = False
        machine.call(
            FUNC,
            new_val,
            regs={"eax": unit if has_unit else 0},
            limit=CALL_LIMIT,
        )
        actuals.append((
            state["exited"],
            machine.r32(unit + 0x78),
            machine.r32(unit + 0x7C),
            tuple(state["events"]),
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
