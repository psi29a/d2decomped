#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_0065ec10: Item property func 3 (first-or-draw with ECX==1 AC rule on type-4 items).

    cd tools/emu && .venv/bin/python item_prop_func3_first_or_draw.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 0065ec10
"""

import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x0065EC10
AC_RULE = 0x0065CCC0
DRAW = 0x0065E9E0
STORE = 0x0065EA50
CALL_LIMIT = 20000

CLAIMS = (
    "null_mod_nonzero",
    "ignore_ecx_check",
    "always_draw",
    "never_draw",
    "zero_extend_stat_id",
    "wrong_store_param",
)


def sext16(v):
    v &= 0xFFFF
    return (v - 0x10000) & 0xFFFFFFFF if (v & 0x8000) else v


def model(ecx_in, edx_in, has_item, item_type, has_mod, mod_lo, mod_hi, a2, stat_id, first, a6, a7, draw_ret, store_ret, defect=None):
    if not has_mod:
        return (1 if defect == "null_mod_nonzero" else 0, ())
    events = []
    ecx_ok = True if defect == "ignore_ecx_check" else (ecx_in == 1)
    if has_item and item_type == 4 and ecx_ok:
        sid = (stat_id & 0xFFFF) if defect == "zero_extend_stat_id" else sext16(stat_id)
        events.append(("ac", sid))
    do_draw = (
        True
        if defect == "always_draw"
        else (False if defect == "never_draw" else first == 0)
    )
    if do_draw:
        events.append(("draw", has_item, mod_lo, mod_hi))
        val = draw_ret
    else:
        val = first
    param = 1 if defect == "wrong_store_param" else 0
    events.append(("store", has_item, a7, edx_in, True, a2, stat_id, param, val, a6))
    return (store_ret, tuple(events))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x65EC10)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    item_buf = machine.alloc(0x40)
    mod_buf = machine.alloc(0x40)
    state = {"events": [], "draw_ret": 0, "store_ret": 0}

    def on_ac(e):
        state["events"].append(("ac", e.arg(0)))
        return 0

    def on_draw(e):
        state["events"].append((
            "draw",
            e.mu.reg_read(UC_X86_REG_ECX) == item_buf,
            e.mu.reg_read(UC_X86_REG_EDX),
            e.arg(0),
        ))
        return state["draw_ret"]

    def on_store(e):
        state["events"].append((
            "store",
            e.mu.reg_read(UC_X86_REG_ECX) == item_buf,
            e.mu.reg_read(UC_X86_REG_EDX),
            e.arg(0),
            e.arg(1) == mod_buf,
            e.arg(2),
            e.arg(3),
            e.arg(4),
            e.arg(5),
            e.arg(6),
        ))
        return state["store_ret"]

    machine.hook(AC_RULE, on_ac, 1)
    machine.hook(DRAW, on_draw, 1)
    machine.hook(STORE, on_store, 7)

    rng = random.Random(args.seed)
    cases = [
        (1, 0x10, True, 4, False, 1, 5, 0x20, 0x1F, 0, 0x30, 0x40, 7, 0xAA),
        (1, 0x11, True, 4, True, 1, 5, 0x21, 0x8001, 0, 0x31, 0x41, 8, 0xBB),
        (0, 0x12, True, 4, True, 2, 9, 0x22, 0x0010, 99, 0x32, 0x42, 9, 0xCC),
        (1, 0x13, True, 3, True, 3, 7, 0x23, 0x0015, 42, 0x33, 0x43, 10, 0xDD),
    ]
    for _ in range(args.count):
        cases.append((
            rng.choice((0, 1, 1, 2)),
            rng.getrandbits(32),
            rng.choice((False, True, True)),
            rng.choice((0, 3, 4, 4)),
            rng.choice((False, True, True, True)),
            rng.getrandbits(32),
            rng.getrandbits(32),
            rng.getrandbits(32),
            rng.choice((0x1F, 0x8001, 0xFFFF, rng.getrandbits(32))),
            rng.choice((0, 0, 1, rng.getrandbits(32))),
            rng.getrandbits(32),
            rng.getrandbits(32),
            rng.getrandbits(32),
            rng.getrandbits(32),
        ))

    actuals = []
    for c in cases:
        ecx_in, edx_in, hi_flag, itype, hm, mlo, mhi, a2, sid, first, a6, a7, dret, sret = c
        machine.w32(item_buf, itype)
        machine.w32(mod_buf + 8, mlo)
        machine.w32(mod_buf + 0xC, mhi)
        state["events"].clear()
        state["draw_ret"] = dret
        state["store_ret"] = sret
        eax = machine.call(
            FUNC,
            item_buf if hi_flag else 0,
            mod_buf if hm else 0,
            a2,
            sid,
            0,
            first,
            a6,
            a7,
            0,
            ecx=ecx_in,
            edx=edx_in,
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
