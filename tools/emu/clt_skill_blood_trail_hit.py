#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_004c7f00: Client skill blood-trail hit handler.

    cd tools/emu && .venv/bin/python clt_skill_blood_trail_hit.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 004c7f00
"""

import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x004C7F00
UNIT_TARGET = 0x004648F0
MON_FLAG = 0x00621F60
BLOOD_TRAIL = 0x004AF890
CALL_LIMIT = 20000

CLAIMS = (
    "skip_flag_or",
    "wrong_flag_bit",
    "wrong_trail_count",
    "wrong_trail_flag",
    "ignore_mon_flag",
    "wrong_return_ok",
)


def model(unit_ptr, init_flags, target, mon_flag, defect=None):
    events = [("target", unit_ptr)]
    flags = init_flags
    if target == 0:
        return (0, flags, tuple(events))
    events.append(("mon_flag", target))
    if mon_flag == 0 and defect != "ignore_mon_flag":
        return (0, flags, tuple(events))
    if unit_ptr != 0 and defect != "skip_flag_or":
        bit = 0x20 if defect == "wrong_flag_bit" else 0x40
        flags |= bit
    cnt = 3 if defect == "wrong_trail_count" else 5
    tflag = 1 if defect == "wrong_trail_flag" else 0
    events.append(("blood", target, cnt, tflag))
    ret = 0 if defect == "wrong_return_ok" else 1
    return (ret, flags, tuple(events))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x4C7F00)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    unit_buf = machine.alloc(0x100)
    state = {"events": [], "target": 0, "mon_flag": 0}

    def on_target(e):
        state["events"].append(("target", e.mu.reg_read(UC_X86_REG_ECX)))
        return state["target"]

    def on_mflag(e):
        state["events"].append(("mon_flag", e.arg(0)))
        return state["mon_flag"]

    def on_blood(e):
        state["events"].append(("blood", e.mu.reg_read(UC_X86_REG_ECX), e.mu.reg_read(UC_X86_REG_EDX), e.arg(0)))
        return 0

    machine.hook(UNIT_TARGET, on_target, 0)
    machine.hook(MON_FLAG, on_mflag, 1)
    machine.hook(BLOOD_TRAIL, on_blood, 1)

    rng = random.Random(args.seed)
    cases = [
        (unit_buf, 0x00, 0, 1),
        (unit_buf, 0x00, 0x5000, 0),
        (unit_buf, 0x05, 0x5000, 1),
        (0, 0x05, 0x5000, 1),
    ]
    for _ in range(args.count):
        uptr = unit_buf if rng.random() < 0.85 else 0
        tgt = 0 if rng.random() < 0.25 else rng.randint(1, 0x7FFFFFFF)
        mf = rng.choice((0, 1, 2))
        cases.append((uptr, rng.getrandbits(32), tgt, mf))

    actuals = []
    for uptr, iflags, tgt, mf in cases:
        machine.w32(unit_buf + 0xC4, iflags)
        state["events"].clear()
        state["target"] = tgt
        state["mon_flag"] = mf
        eax = machine.call(FUNC, 0, ecx=uptr, limit=CALL_LIMIT)
        actuals.append((eax & 0xFFFFFFFF, machine.r32(unit_buf + 0xC4), tuple(state["events"])))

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
