#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_0051e440: Create/overwrite a file, write buffer, stamp FILETIME, and close handle.

    cd tools/emu && .venv/bin/python bnclient_write_cached_file.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 0051e440
"""

import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x0051E440
FN_CREATE = 0x00406960
FN_WRITE = 0x004069D0
FN_CLOSE = 0x004069A0
IAT_SET_FILE_TIME = 0x006CC3A8
CALL_LIMIT = 20000

CLAIMS = (
    "wrong_access_flags",
    "write_on_invalid_handle",
    "skip_setfiletime",
    "skip_close_handle",
    "swap_data_and_len",
    "wrong_creation_disposition",
)


def fixed_cases():
    return [
        (0xFFFFFFFF, 0x1000, 0x2000, 0x3000, 0x40),
        (0x1234, 0x1000, 0x2000, 0x3000, 0x40),
        (0x0, 0x1100, 0x2100, 0x3100, 0),
        (0x7777, 0x1200, 0x2200, 0x3200, 1460),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    return [
        (
            rng.choice((0xFFFFFFFF, 0xFFFFFFFF, rng.randint(1, 0xFFFF))),
            rng.getrandbits(32),
            rng.getrandbits(32),
            rng.getrandbits(32),
            rng.randint(0, 0x10000),
        )
        for _ in range(count)
    ]


def model(handle, path_ptr, ft_ptr, data_ptr, data_len, defect=None):
    access = 0x80000000 if defect == "wrong_access_flags" else 0x40000000
    disp = 3 if defect == "wrong_creation_disposition" else 2
    events = [("create", path_ptr, access, 0, 0, disp, 0x80, 0)]
    if handle != 0xFFFFFFFF or defect == "write_on_invalid_handle":
        if defect == "swap_data_and_len":
            events.append(("write", handle, data_len, data_ptr, 0))
        else:
            events.append(("write", handle, data_ptr, data_len, 0))
        if defect != "skip_setfiletime":
            events.append(("settime", handle, ft_ptr, ft_ptr, ft_ptr))
        if defect != "skip_close_handle":
            events.append(("close", handle))
    return tuple(events)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x51E440)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    events = []
    cur_handle = [0]

    def h_create(e):
        events.append((
            "create",
            e.mu.reg_read(UC_X86_REG_ECX),
            e.mu.reg_read(UC_X86_REG_EDX),
            e.arg(0),
            e.arg(1),
            e.arg(2),
            e.arg(3),
            e.arg(4),
        ))
        return cur_handle[0]

    def h_write(e):
        events.append((
            "write",
            e.mu.reg_read(UC_X86_REG_ECX),
            e.mu.reg_read(UC_X86_REG_EDX),
            e.arg(0),
            e.arg(2),
        ))
        return 1

    def h_settime(e):
        events.append(("settime", e.arg(0), e.arg(1), e.arg(2), e.arg(3)))
        return 1, 4

    def h_close(e):
        events.append(("close", e.mu.reg_read(UC_X86_REG_ECX)))
        return 1

    machine.hook(FN_CREATE, h_create, 5)
    machine.hook(FN_WRITE, h_write, 3)
    machine.hook(FN_CLOSE, h_close, 0)
    machine.slots[machine.r32(IAT_SET_FILE_TIME)] = ("SetFileTime", h_settime)

    cases = fixed_cases() + gen_cases(args.count, args.seed)
    actuals = []
    for handle, path_ptr, ft_ptr, data_ptr, data_len in cases:
        events.clear()
        cur_handle[0] = handle
        machine.call(FUNC, data_ptr, data_len, ecx=path_ptr, regs={"edi": ft_ptr}, limit=CALL_LIMIT)
        actuals.append(tuple(events))

    for idx, (c, act) in enumerate(zip(cases, actuals, strict=True)):
        exp = model(*c)
        assert act == exp, f"case {idx} mismatch: actual={act} expected={exp}"

    print(f"OK: {len(cases)} cases")
    if args.mutation_check:
        for defect in CLAIMS:
            caught = any(
                act != model(*c, defect=defect)
                for c, act in zip(cases, actuals, strict=True)
            )
            assert caught, f"mutation not caught: {defect}"
        print(f"MUTATION-CHECK OK: {len(CLAIMS)}/{len(CLAIMS)} caught")


if __name__ == "__main__":
    main()
