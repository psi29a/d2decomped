# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify the SOURCE/SBMP.CPP wrapper FUN_006c77b0 in stock game.exe 1.14d.

Run: cd tools/emu && .venv/bin/python sbmp_byte_walk_b.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_006c77b0

FUN_006c77b0 (stdcall, `ret 8`): two stack arguments (a0, a1).  It loads EAX
from a1 and EDX from a0, sets ESI to -1, calls FUN_006c7790 (the byte walker,
T43) and returns its EAX unchanged.  The oracle hooks FUN_006c7790 with a
random return value per case, records the callee's incoming EAX / EDX / ESI,
and requires FUN_006c77b0 to propagate that return and to hand it the correct
arguments.  `--mutation-check` plants one defect at a time in the model and
requires each of them to be caught.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_EDX, UC_X86_REG_ESI

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x6C77B0
CALLEE = 0x6C7790
M32 = 0xFFFFFFFF


def want(a0, a1, callee_ret, mutation):
    """The model for FUN_006c77b0, with an optional planted defect.

    Returns (ret, callee_eax, callee_edx, callee_esis) — what the wrapper must
    return and what it must hand to the callee.
    """
    # correct: ret = the callee's EAX; callee got eax=a1, edx=a0, esi=-1
    ret, c_eax, c_edx, c_esis = callee_ret, a1, a0, M32
    if mutation == "swap_args":
        c_eax, c_edx = a0, a1                     # bug: swapped stack args
    elif mutation == "drop_return":
        ret = 0                                    # bug: returns 0, not the callee's
    elif mutation == "return_a0":
        ret = a0                                   # bug: returns a0, not the callee's
    elif mutation == "stride_zero":
        c_esis = 0                                 # bug: passes 0 instead of -1
    return ret, c_eax, c_edx, c_esis


def check_case(machine, a0, a1, callee_ret, mutation):
    """Hook FUN_006c7790 to return `callee_ret` and record its args, call
    FUN_006c77b0, and return (got, want)."""
    captured = {}

    def hook_fn(e):
        captured["eax"] = e.mu.reg_read(UC_X86_REG_EAX)
        captured["edx"] = e.mu.reg_read(UC_X86_REG_EDX)
        captured["esi"] = e.mu.reg_read(UC_X86_REG_ESI)
        return callee_ret                         # EAX; the hook's nstack=0 pops none

    machine.hook(CALLEE, hook_fn, 0)
    got_ret = machine.call(ADDR, a0, a1, limit=100_000)
    want_ret, want_eax, want_edx, want_esis = want(a0, a1, callee_ret, mutation)
    return (got_ret, captured["eax"], captured["edx"], captured["esi"]), \
        (want_ret, want_eax, want_edx, want_esis)


def fixed_cases():
    # (a0, a1, callee_ret): distinct, non-zero values so each planted defect has
    # something to differ from.  a0 != a1 and callee_ret distinct from both.
    return [
        (0x12345678, 0x99999999, 0xDEADBEEF),
        (0x00000001, 0x00000002, 0xCAFEBABE),
        (0xFFFFFFFF, 0x80000000, 0x11111111),
    ]


def random_cases(rng, n):
    return [(rng.getrandbits(32), rng.getrandbits(32), rng.getrandbits(32))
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

    for number, (a0, a1, callee_ret) in enumerate(cases):
        got, want = check_case(machine, a0, a1, callee_ret, None)
        if got != want:
            raise SystemExit(
                f"case {number} FUN_{ADDR:08x} a0={a0:#x} a1={a1:#x} "
                f"got={got} want={want}")
    print(f"ok: {args.count} cases of the SOURCE/SBMP.CPP wrapper "
          f"FUN_{ADDR:08x} (T44, calls FUN_{CALLEE:08x})")
    if args.mutation_check:
        for mutation in ("swap_args", "drop_return", "return_a0", "stride_zero"):
            first_bad = None
            for number, (a0, a1, callee_ret) in enumerate(cases):
                got, want = check_case(machine, a0, a1, callee_ret, mutation)
                if got != want:
                    first_bad = (number, a0, a1, got, want)
                    break
            if first_bad is None:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            number, a0, a1, got, want = first_bad
            print(
                f"caught {mutation}: case {number} a0={a0:#x} a1={a1:#x} "
                f"got={got} want={want}")


if __name__ == "__main__":
    main()
