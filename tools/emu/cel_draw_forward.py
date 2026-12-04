# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_006c8910 (cel_draw_forward) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python cel_draw_forward.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 006c8910

FUN_006c8910 is a stdcall wrapper, `ret 0x14`, with five stack arguments
(a0..a4).  It pushes a4, a2, a1 and a0 (skipping a3 = [ebp+0x14]), calls
FUN_006c84b0 (the GDI cel draw) and returns its EAX unchanged.  The callee
therefore receives (a0, a1, a2, a4).

The oracle hooks FUN_006c84b0 with a random return value per case, records the
callee's four incoming stack arguments, and requires the wrapper to hand it
(a0, a1, a2, a4), to return the callee's EAX, and to leave the stack as it
found it.  `--mutation-check` plants one defect at a time in the model and
requires each of them to be caught.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ESP

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x6C8910
CALLEE = 0x6C84B0
BASE_SP = emu.STACK + emu.STACK_SIZE - 0x1000


def model(a0, a1, a2, a3, a4, callee_ret, mutation):
    """The model for FUN_006c8910, with an optional planted defect.

    Returns (ret, callee_arg0, callee_arg1, callee_arg2, callee_arg3, esp_after)
    — what the wrapper must return, what it must hand to the callee, and the
    stack pointer it must leave behind.
    """
    # correct: ret = the callee's EAX; callee got (a0, a1, a2, a4); a3 is skipped;
    # the stack is cleaned up (ret 0x14)
    ret, c0, c1, c2, c3 = callee_ret, a0, a1, a2, a4
    esp_after = BASE_SP
    if mutation == "pass_a3":
        c3 = a3                            # bug: passes a3 instead of a4
    elif mutation == "drop_a0":
        c0 = 0                              # bug: passes 0 instead of a0
    elif mutation == "drop_a1":
        c1 = 0                              # bug: passes 0 instead of a1
    elif mutation == "drop_a2":
        c2 = 0                              # bug: passes 0 instead of a2
    elif mutation == "drop_a4":
        c3 = 0                              # bug: passes 0 instead of a4
    elif mutation == "drop_return":
        ret = 0                             # bug: returns 0, not the callee's
    elif mutation == "swap_a0_a4":
        c0, c3 = a4, a0                     # bug: a0 and a4 swapped
    elif mutation == "ret_no_cleanup":
        esp_after = (BASE_SP - 8) & 0xFFFFFFFF   # bug: ret 0xc, leaves two args
    return (ret, c0, c1, c2, c3, esp_after)


def fixed_cases():
    # (a0, a1, a2, a3, a4, callee_ret): distinct non-zero values so each planted
    # defect is caught on the first fixed case.
    return [
        (0x12345678, 0x99999999, 0xABCDEF01, 0x55555555, 0xCAFEBABE, 0xDEADBEEF),
        (0x00000001, 0x00000002, 0x00000003, 0x00000004, 0x00000005, 0xCAFEBABE),
        (0xFFFFFFFF, 0x80000000, 0x40000000, 0x11111111, 0x22222222, 0x11111111),
    ]


def random_cases(rng, n):
    return [(rng.getrandbits(32), rng.getrandbits(32), rng.getrandbits(32),
             rng.getrandbits(32), rng.getrandbits(32), rng.getrandbits(32))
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

    def run_case(a0, a1, a2, a3, a4, callee_ret):
        state["callee_ret"] = callee_ret
        state["args"] = None
        got_ret = machine.call(ADDR, a0, a1, a2, a3, a4, limit=100_000)
        got_args = state["args"] if state["args"] is not None else (None, None, None, None)
        esp_after = machine.mu.reg_read(UC_X86_REG_ESP)
        return (got_ret, *got_args, esp_after)

    for number, (a0, a1, a2, a3, a4, callee_ret) in enumerate(cases):
        got = run_case(a0, a1, a2, a3, a4, callee_ret)
        want = model(a0, a1, a2, a3, a4, callee_ret, None)
        if got != want:
            raise SystemExit(
                f"case {number} a0={a0:#x} a1={a1:#x} a2={a2:#x} a3={a3:#x} "
                f"a4={a4:#x} got={got} want={want}")
    print(f"ok: {len(cases)} cases of FUN_006c8910 (cel_draw_forward)")
    if args.mutation_check:
        for mutation in (
            "pass_a3", "drop_a0", "drop_a1", "drop_a2", "drop_a4",
            "drop_return", "swap_a0_a4", "ret_no_cleanup"):
            first_bad = None
            for number, (a0, a1, a2, a3, a4, callee_ret) in enumerate(cases):
                got = run_case(a0, a1, a2, a3, a4, callee_ret)
                want = model(a0, a1, a2, a3, a4, callee_ret, mutation)
                if got != want:
                    first_bad = (number, a0, a1, a2, a3, a4, got, want)
                    break
            if first_bad is None:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            number, a0, a1, a2, a3, a4, got, want = first_bad
            print(
                f"caught {mutation}: case {number} a0={a0:#x} a1={a1:#x} "
                f"a2={a2:#x} a3={a3:#x} a4={a4:#x} got={got} want={want}")


if __name__ == "__main__":
    main()
