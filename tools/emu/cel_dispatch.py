# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_006c8c00 (cel_dispatch) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python cel_dispatch.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 006c8c00

FUN_006c8c00 is a stdcall wrapper, `ret 0x10`, with four stack arguments
(a0..a3).  It classifies the low byte of a3 ([ebp+0x14]): 0xC0 or above ->
5, 0x80 or above -> 2, 0x40 or above -> 1, 0 -> no call, otherwise (1..0x3F)
-> 0.  When it is not 0 it pushes that code, a2, a1 and a0 and calls
FUN_006c8a60, returning the callee's EAX; when the byte is 0 it makes no
call and returns 0 (EAX starts at 0 and only AL is written).

The oracle hooks FUN_006c8a60 with a random return value per case, records the
callee's four incoming stack arguments (or that it was not called), and
requires the callee to receive (a0, a1, a2, code), to return the callee's EAX,
to skip the call when the byte is 0, and to leave the stack as it found it.
`--mutation-check` plants one defect at a time in the model and requires each
of them to be caught.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ESP

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x6C8C00
CALLEE = 0x6C8A60
BASE_SP = emu.STACK + emu.STACK_SIZE - 0x1000


def classify(al):
    """The code FUN_006c8c00 derives from the low byte of a3, or None when the
    callee is not called (al == 0)."""
    if al >= 0xC0:
        return 5
    if al >= 0x80:
        return 2
    if al >= 0x40:
        return 1
    if al == 0:
        return None
    return 0


def model(a0, a1, a2, a3, callee_ret, mutation):
    """The model for FUN_006c8c00, with an optional planted defect.

    Returns (ret, callee_arg0, callee_arg1, callee_arg2, callee_arg3, esp_after)
    — what the wrapper must return, what it must hand to the callee (None when
    the callee is not called), and the stack pointer it must leave behind.
    """
    code = classify(a3 & 0xFF)
    if code is None:
        ret = 0                            # EAX starts at 0; only AL is written, then no call
        c0 = c1 = c2 = c3 = None
    else:
        ret = callee_ret                   # the callee's EAX
        c0, c1, c2, c3 = a0, a1, a2, code  # push order code, a2, a1, a0 -> args (a0, a1, a2, code)
    esp_after = BASE_SP
    if mutation == "wrong_code_high":
        if c3 == 5:
            c3 = 4                          # bug: 0xC0+ -> 4 instead of 5
    elif mutation == "wrong_code_mid":
        if c3 == 2:
            c3 = 3                          # bug: 0x80+ -> 3 instead of 2
    elif mutation == "wrong_code_low":
        if c3 == 1:
            c3 = 2                          # bug: 0x40+ -> 2 instead of 1
    elif mutation == "wrong_code_zero":
        if c3 == 0:
            c3 = 1                          # bug: 1..0x3F -> 1 instead of 0
    elif mutation == "call_on_zero":
        if c3 is None:
            ret = callee_ret                # bug: calls the callee with code 0 when al == 0
            c0, c1, c2, c3 = a0, a1, a2, 0
    elif mutation == "no_call_on_nonzero":
        if c3 == 0:
            ret = 0                         # bug: skips the call for 1..0x3F
            c0 = c1 = c2 = c3 = None
    elif mutation == "drop_return":
        if c3 is not None:
            ret = 0                         # bug: returns 0, not the callee's
    elif mutation == "swap_a0_a2":
        if c3 is not None:
            c0, c2 = c2, c0                 # bug: a0 and a2 swapped
    elif mutation == "drop_a0":
        if c3 is not None:
            c0 = 0                          # bug: passes 0 instead of a0
    elif mutation == "drop_a1":
        if c3 is not None:
            c1 = 0                          # bug: passes 0 instead of a1
    elif mutation == "drop_a2":
        if c3 is not None:
            c2 = 0                          # bug: passes 0 instead of a2
    elif mutation == "ret_no_cleanup":
        esp_after = (BASE_SP - 4) & 0xFFFFFFFF   # bug: ret 0xc, leaves one arg
    return (ret, c0, c1, c2, c3, esp_after)


def fixed_cases():
    # (a0, a1, a2, a3, callee_ret): a3's low byte covers every boundary, with
    # distinct non-zero a0/a1/a2 and a non-zero callee_ret so each planted
    # defect is caught on the first fixed case.
    return [
        (0x12345678, 0x99999999, 0xABCDEF01, 0x00, 0xDEADBEEF),   # al=0 (no call)
        (0x12345678, 0x99999999, 0xABCDEF01, 0x01, 0xDEADBEEF),   # al=1
        (0x12345678, 0x99999999, 0xABCDEF01, 0x3F, 0xDEADBEEF),   # al=0x3F
        (0x12345678, 0x99999999, 0xABCDEF01, 0x40, 0xDEADBEEF),   # al=0x40
        (0x12345678, 0x99999999, 0xABCDEF01, 0x7F, 0xDEADBEEF),   # al=0x7F
        (0x12345678, 0x99999999, 0xABCDEF01, 0x80, 0xDEADBEEF),   # al=0x80
        (0x12345678, 0x99999999, 0xABCDEF01, 0xBF, 0xDEADBEEF),   # al=0xBF
        (0x12345678, 0x99999999, 0xABCDEF01, 0xC0, 0xDEADBEEF),   # al=0xC0
        (0x12345678, 0x99999999, 0xABCDEF01, 0xFF, 0xDEADBEEF),   # al=0xFF
    ]


def random_cases(rng, n):
    return [(rng.getrandbits(32), rng.getrandbits(32), rng.getrandbits(32),
             rng.getrandbits(32), rng.getrandbits(32))
            for _ in range(n)]


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=1000)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    rng = random.Random(args.seed)
    cases = fixed_cases() + random_cases(rng, args.count - len(fixed_cases()))

    state = {"callee_ret": 0, "args": None}

    def hook_fn(e):
        state["args"] = (e.arg(0), e.arg(1), e.arg(2), e.arg(3))
        return state["callee_ret"]

    machine.hook(CALLEE, hook_fn, 4)

    def run_case(a0, a1, a2, a3, callee_ret):
        state["callee_ret"] = callee_ret
        state["args"] = None
        got_ret = machine.call(ADDR, a0, a1, a2, a3, limit=100_000)
        got_args = state["args"] if state["args"] is not None else (None, None, None, None)
        esp_after = machine.mu.reg_read(UC_X86_REG_ESP)
        return (got_ret, *got_args, esp_after)

    for number, (a0, a1, a2, a3, callee_ret) in enumerate(cases):
        got = run_case(a0, a1, a2, a3, callee_ret)
        want = model(a0, a1, a2, a3, callee_ret, None)
        if got != want:
            raise SystemExit(
                f"case {number} a0={a0:#x} a1={a1:#x} a2={a2:#x} a3={a3:#x} "
                f"got={got} want={want}")
    print(f"ok: {len(cases)} cases of FUN_006c8c00 (cel_dispatch)")
    if args.mutation_check:
        for mutation in (
            "wrong_code_high", "wrong_code_mid", "wrong_code_low", "wrong_code_zero",
            "call_on_zero", "no_call_on_nonzero", "drop_return", "swap_a0_a2",
            "drop_a0", "drop_a1", "drop_a2", "ret_no_cleanup"):
            first_bad = None
            for number, (a0, a1, a2, a3, callee_ret) in enumerate(cases):
                got = run_case(a0, a1, a2, a3, callee_ret)
                want = model(a0, a1, a2, a3, callee_ret, mutation)
                if got != want:
                    first_bad = (number, a0, a1, a2, a3, got, want)
                    break
            if first_bad is None:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            number, a0, a1, a2, a3, got, want = first_bad
            print(
                f"caught {mutation}: case {number} a0={a0:#x} a1={a1:#x} "
                f"a2={a2:#x} a3={a3:#x} got={got} want={want}")


if __name__ == "__main__":
    main()
