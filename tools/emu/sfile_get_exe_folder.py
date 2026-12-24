#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_004160a0: Thread-safely lazily initialize and copy the cached exe folder path, returning 1.

    cd tools/emu && .venv/bin/python sfile_get_exe_folder.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 004160a0
"""

import argparse
import hashlib
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x004160A0
IAT_ENTER_CS = 0x006CC218
IAT_LEAVE_CS = 0x006CC214
CS_ADDR = 0x00779068
EXE_DIR_BUF = 0x00778F28
FN_INIT = 0x004158E0
FN_STRCOPY = 0x004135D0
CALL_LIMIT = 20000

CLAIMS = (
    "skip_enter_cs",
    "always_call_init",
    "never_call_init",
    "swap_copy_args",
    "skip_leave_cs",
    "return_zero",
)


def model(buf, size, first_byte, defect=None):
    calls = []
    if defect != "skip_enter_cs":
        calls.append(("enter_cs", CS_ADDR))
    need_init = (
        True
        if defect == "always_call_init"
        else False
        if defect == "never_call_init"
        else (first_byte == 0)
    )
    if need_init:
        calls.append(("init",))
    if defect == "swap_copy_args":
        calls.append(("copy", EXE_DIR_BUF, buf & 0xFFFFFFFF, size & 0xFFFFFFFF))
    else:
        calls.append(("copy", buf & 0xFFFFFFFF, EXE_DIR_BUF, size & 0xFFFFFFFF))
    if defect != "skip_leave_cs":
        calls.append(("leave_cs", CS_ADDR))
    ret = 0 if defect == "return_zero" else 1
    return (ret, tuple(calls))


def fixed_cases():
    return [
        (0x20000000, 0x104, 0x00),
        (0x20000100, 0x104, ord("C")),
        (0x20000200, 0x000, 0x00),
        (0x20000300, 0x020, ord("D")),
        (0x20000400, 0x200, 0xFF),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    for _ in range(count):
        buf = rng.getrandbits(32)
        size = rng.choice((0, 1, 0x40, 0x104, 0x200, rng.getrandbits(32)))
        first_byte = rng.choice((0, 0, ord("C"), ord("Z"), rng.randint(1, 255)))
        cases.append((buf, size, first_byte))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x4160A0)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    log = []

    def h_enter(e):
        log.append(("enter_cs", e.arg(0)))
        return (0, 1)

    def h_leave(e):
        log.append(("leave_cs", e.arg(0)))
        return (0, 1)

    def h_init(e):
        log.append(("init",))
        return 0

    def h_copy(e):
        log.append(("copy", e.arg(0), e.arg(1), e.arg(2)))
        return 0

    enter_slot = machine.r32(IAT_ENTER_CS)
    leave_slot = machine.r32(IAT_LEAVE_CS)
    machine.slots[enter_slot] = ("EnterCriticalSection", h_enter)
    machine.slots[leave_slot] = ("LeaveCriticalSection", h_leave)
    machine.hook(FN_INIT, h_init, 0)
    machine.hook(FN_STRCOPY, h_copy, 3)

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for buf, size, first_byte in cases:
        log.clear()
        machine.mu.mem_write(EXE_DIR_BUF, bytes([first_byte & 0xFF]))
        eax = machine.call(FUNC, buf, size, limit=CALL_LIMIT)
        actuals.append((eax & 0xFFFFFFFF, tuple(log)))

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
