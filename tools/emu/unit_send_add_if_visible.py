#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_005531e0: Send unit add-packet when unit passes FUN_00620f50 and lacks flag 0x10.

    cd tools/emu && .venv/bin/python unit_send_add_if_visible.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 005531e0
"""

import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x005531E0
UNIT_PRED = 0x00620F50
SEND_ADD = 0x00538410
FLAG_MASK = 0x10
CALL_LIMIT = 5000

CLAIMS = (
    "skip_pred_check",
    "invert_pred_check",
    "reject_null_unit_after_pred",
    "wrong_flag_bit",
    "invert_flag_check",
    "swap_send_regs",
)


def model(has_unit, ctx, pred_ret, flags, unit, defect=None):
    unit_ptr = unit if has_unit else 0
    events = [("pred", unit_ptr)]
    pred_ok = (
        True
        if defect == "skip_pred_check"
        else ((pred_ret == 0) if defect == "invert_pred_check" else (pred_ret != 0))
    )
    if not pred_ok:
        return tuple(events)
    if not has_unit:
        if defect == "reject_null_unit_after_pred":
            return tuple(events)
    else:
        mask = 0x08 if defect == "wrong_flag_bit" else FLAG_MASK
        blocked = ((flags & mask) == 0) if defect == "invert_flag_check" else ((flags & mask) != 0)
        if blocked:
            return tuple(events)
    if defect == "swap_send_regs":
        events.append(("send", unit_ptr, ctx))
    else:
        events.append(("send", ctx, unit_ptr))
    return tuple(events)


def fixed_cases():
    return [
        (True, 0x7000, 0, 0x00),
        (False, 0x7000, 1, 0x00),
        (True, 0x7000, 1, 0x08),
        (True, 0x7000, 1, 0x10),
        (True, 0x7000, 1, 0xEF),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    out = list(fixed_cases())
    for _ in range(count):
        out.append((
            rng.choice((False, True, True, True)),
            rng.getrandbits(32),
            rng.choice((0, 1, 1, 2)),
            rng.choice((0x00, 0x08, 0x10, 0x18, 0xFF, rng.getrandbits(32))),
        ))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x5531E0)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    unit = machine.alloc(0x100)
    state = {"events": [], "pred_ret": 0}

    def on_pred(e):
        state["events"].append(("pred", e.arg(0)))
        return state["pred_ret"]

    def on_send(e):
        state["events"].append((
            "send",
            e.mu.reg_read(UC_X86_REG_ECX),
            e.mu.reg_read(UC_X86_REG_EDX),
        ))
        return 0

    machine.hook(UNIT_PRED, on_pred, 1)
    machine.hook(SEND_ADD, on_send, 0)

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for has_unit, ctx, pred_ret, flags in cases:
        state["events"].clear()
        state["pred_ret"] = pred_ret
        machine.w32(unit + 0xC4, flags)
        machine.call(FUNC, ecx=(unit if has_unit else 0), edx=ctx, limit=CALL_LIMIT)
        actuals.append(tuple(state["events"]))

    for idx, (c, act) in enumerate(zip(cases, actuals, strict=True)):
        exp = model(*c, unit=unit)
        assert act == exp, f"case {idx} mismatch: actual={act} expected={exp}"

    if args.mutation_check:
        for defect in CLAIMS:
            caught = any(
                act != model(*c, unit=unit, defect=defect)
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
