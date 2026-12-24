#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_00416160: Return Storm archive member expected checksum.

    cd tools/emu && .venv/bin/python sfile_get_archive_checksum.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 00416160
"""

import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_ECX

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x00416160
IAT_ENTER_CS = 0x006CC218
IAT_LEAVE_CS = 0x006CC214
STUB_ENTER_CS = 0x00401000
STUB_LEAVE_CS = 0x00401010
FN_RESOLVE = 0x00415950
DAT_CS = 0x00779068
CALL_LIMIT = 20000

CLAIMS = (
    "skip_enter_cs",
    "skip_leave_cs",
    "ignore_resolve_fail",
    "ignore_mode_minus1_check",
    "wrong_checksum_offset",
    "return_zero_on_valid",
)


def model(handle, resolved_ok, mode_110, chk_18, alt_14, defect=None):
    events = []
    if defect != "skip_enter_cs":
        events.append(("enter_cs", DAT_CS))
    events.append(("resolve", handle & 0xFFFFFFFF))
    ok_res = resolved_ok or (defect == "ignore_resolve_fail")
    ok_mode = ((mode_110 & 0xFFFFFFFF) == 0xFFFFFFFF) or (defect == "ignore_mode_minus1_check")
    if ok_res and ok_mode:
        if defect == "return_zero_on_valid":
            ret = 0
        elif defect == "wrong_checksum_offset":
            ret = alt_14 & 0xFFFFFFFF
        else:
            ret = chk_18 & 0xFFFFFFFF
    else:
        ret = 0
    if defect != "skip_leave_cs":
        events.append(("leave_cs", DAT_CS))
    return (ret, tuple(events))


def fixed_cases():
    return [
        (0x1001, False, 0xFFFFFFFF, 0x12345678, 0x99999999),
        (0x1002, True, 0, 0x12345678, 0x99999999),
        (0x1003, True, 0xFFFFFFFF, 0xDEADBEEF, 0xCAFEBABE),
        (0x1004, True, 1, 0xAAAAAAAA, 0xBBBBBBBB),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    for _ in range(count):
        cases.append((
            rng.getrandbits(32),
            rng.choice([False, True, True]),
            rng.choice([0, 1, 0xFFFFFFFF, 0xFFFFFFFF]),
            rng.getrandbits(32),
            rng.getrandbits(32),
        ))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x416160)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    file_obj = machine.alloc(0x140)
    blk_obj = machine.alloc(0x40)
    file_view = machine.view("sfile_record", file_obj)
    blk_view = machine.view("sfile_block", blk_obj)
    machine.w32(IAT_ENTER_CS, STUB_ENTER_CS)
    machine.w32(IAT_LEAVE_CS, STUB_LEAVE_CS)
    state = {"events": [], "resolved_ok": False}

    def on_enter(e):
        state["events"].append(("enter_cs", e.arg(0)))
        return 0

    def on_leave(e):
        state["events"].append(("leave_cs", e.arg(0)))
        return 0

    def on_resolve(e):
        out_ptr = e.mu.reg_read(UC_X86_REG_EAX)
        state["events"].append(("resolve", e.mu.reg_read(UC_X86_REG_ECX)))
        if state["resolved_ok"]:
            e.w32(out_ptr, file_obj)
            return 1
        return 0

    machine.hook(STUB_ENTER_CS, on_enter, 1)
    machine.hook(STUB_LEAVE_CS, on_leave, 1)
    machine.hook(FN_RESOLVE, on_resolve, 0)

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for handle, resolved_ok, mode_110, chk_18, alt_14 in cases:
        state["events"].clear()
        state["resolved_ok"] = resolved_ok
        file_view.handle = mode_110
        file_view.block = blk_obj
        machine.w32(blk_obj + 0x14, alt_14)  # wrong-offset canary
        blk_view.checksum = chk_18
        ret = machine.call(FUNC, handle, limit=CALL_LIMIT) & 0xFFFFFFFF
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
