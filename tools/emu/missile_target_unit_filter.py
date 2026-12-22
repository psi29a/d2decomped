#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_004ccf40: Missile candidate target unit filter.

    cd tools/emu && .venv/bin/python missile_target_unit_filter.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 004ccf40
"""

import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x004CCF40
STATE_CHECK = 0x00639DF0
RANGE_CHECK = 0x0064A470
OWNER_CHECK = 0x00465C60
STATE_56 = 0x56
CALL_LIMIT = 20000

CLAIMS = (
    "skip_bit3_check",
    "skip_bit2_check",
    "ignore_row_188_flag",
    "invert_range_check",
    "ignore_row_187_flag",
    "call_owner_when_null",
)


def model(has_target, flags, r188, r187, has_owner, st_ret, rng_ret, own_ret, missile, defect=None):
    if not has_target:
        return (0, ())
    b3 = True if defect == "skip_bit3_check" else bool((flags >> 3) & 1)
    b2 = True if defect == "skip_bit2_check" else bool((flags >> 2) & 1)
    if not b3 or not b2:
        return (0, ())
    events = []
    if r188 != 0 or defect == "ignore_row_188_flag":
        events.append(("state", STATE_56))
        if st_ret != 0:
            return (0, tuple(events))
    events.append(("range", missile))
    bad_rng = (rng_ret == 0) if defect == "invert_range_check" else (rng_ret != 0)
    if bad_rng:
        return (0, tuple(events))
    if has_owner or defect == "call_owner_when_null":
        events.append(("owner", has_owner))
        if own_ret == 0 and (True if defect == "ignore_row_187_flag" else r187 == 0):
            return (0, tuple(events))
    return (1, tuple(events))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x4CCF40)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    target = machine.alloc(0x100)
    row = machine.alloc(0x200)
    owner = machine.alloc(0x40)
    state = {"events": [], "st_ret": 0, "rng_ret": 0, "own_ret": 0}

    def on_state(e):
        assert e.arg(0) == target
        state["events"].append(("state", e.arg(1)))
        return state["st_ret"]

    def on_range(e):
        assert e.arg(1) == target
        state["events"].append(("range", e.arg(0)))
        return state["rng_ret"]

    def on_owner(e):
        assert e.mu.reg_read(UC_X86_REG_EDX) == target
        state["events"].append(("owner", e.mu.reg_read(UC_X86_REG_ECX) == owner))
        return state["own_ret"]

    machine.hook(STATE_CHECK, on_state, 2)
    machine.hook(RANGE_CHECK, on_range, 2)
    machine.hook(OWNER_CHECK, on_owner, 0)

    rng = random.Random(args.seed)
    cases = [
        (False, 0xC, 0, 0, True, 0, 0, 1, 0x111),
        (True, 0x4, 0, 0, True, 0, 0, 1, 0x111),
        (True, 0x8, 0, 0, True, 0, 0, 1, 0x111),
        (True, 0xC, 1, 0, True, 1, 0, 1, 0x222),
        (True, 0xC, 0, 0, True, 0, 1, 1, 0x333),
        (True, 0xC, 0, 0, True, 0, 0, 0, 0x444),
        (True, 0xC, 0, 1, True, 0, 0, 0, 0x555),
        (True, 0xC, 0, 0, False, 0, 0, 0, 0x666),
    ]
    for _ in range(args.count):
        cases.append((
            rng.choice((False, True, True, True)),
            rng.choice((0, 0x4, 0x8, 0xC, 0xC, 0xFF)),
            rng.choice((0, 1)),
            rng.choice((0, 1)),
            rng.choice((False, True, True)),
            rng.choice((0, 0, 1)),
            rng.choice((0, 0, 1)),
            rng.choice((0, 1)),
            rng.getrandbits(32),
        ))

    actuals = []
    for ht, fl, r188, r187, ho, sr, rr, or_, mis in cases:
        machine.w32(target + 0xC4, fl)
        machine.mu.mem_write(row + 0x188, bytes([r188]))
        machine.mu.mem_write(row + 0x187, bytes([r187]))
        state["events"].clear()
        state["st_ret"] = sr
        state["rng_ret"] = rr
        state["own_ret"] = or_
        eax = machine.call(
            FUNC,
            mis,
            regs={"esi": target if ht else 0, "ebx": row, "edi": owner if ho else 0},
            limit=CALL_LIMIT,
        )
        actuals.append((eax & 0xFFFFFFFF, tuple(state["events"])))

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
