# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify the SOURCE/SBMP.CPP table-call twins in stock game.exe 1.14d.

Run: cd tools/emu && .venv/bin/python sbmp_table_call.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_006c7900 FUN_006c7920 FUN_006c7940

Each twin (T45–T47) is a stdcall wrapper, `ret 0xc`, with three stack
arguments (a0, a1, a2).  It reads a0 = [ebp+8], a1 = [ebp+0xc], a2 =
[ebp+0x10]; sets ECX = a1; pushes a0 then a table constant; calls
FUN_006c77f0 and returns its EAX unchanged.  The three twins differ only in
the table constant they push:

    FUN_006c7900 -> 0x6fcdc0
    FUN_006c7920 -> 0x6fcfc0
    FUN_006c7940 -> 0x6fd1c0

The oracle hooks FUN_006c77f0 with a random return value per case, records
the callee's incoming EAX / ECX and two stack arguments, and requires each
twin to hand it (a2, a1, table, a0) and to return the callee's EAX.
`--mutation-check` plants one defect at a time in the model and requires each
of them to be caught.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_ECX

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
CALLEE = 0x6C77F0
M32 = 0xFFFFFFFF

# One entry per twin committed so far: (address, name, table constant).
TWINS = [
    (0x6C7900, "sbmp_table_call_1", 0x6FCDC0),
    (0x6C7920, "sbmp_table_call_2", 0x6FCFC0),
    (0x6C7940, "sbmp_table_call_3", 0x6FD1C0),
]


def want(twin, a0, a1, a2, callee_ret, mutation):
    """The model for one twin, with an optional planted defect.

    Returns (ret, callee_eax_in, callee_ecx_in, callee_stack0, callee_stack1)
    — what the twin must return and what it must hand to the callee.
    """
    addr, name, table = twin
    # correct: ret = the callee's EAX; callee got (eax=a2, ecx=a1, stack0=table, stack1=a0)
    ret, c_eax, c_ecx, c_s0, c_s1 = callee_ret, a2, a1, table, a0
    if mutation == "wrong_table":
        c_s0 = (table ^ 0xDEADBEEF) & M32        # bug: wrong table constant
    elif mutation == "drop_a0":
        c_s1 = 0                                  # bug: passes 0 instead of a0
    elif mutation == "drop_a2":
        c_eax = 0                                  # bug: passes 0 instead of a2
    elif mutation == "drop_a1":
        c_ecx = 0                                  # bug: passes 0 instead of a1
    elif mutation == "drop_return":
        ret = 0                                    # bug: returns 0, not the callee's
    elif mutation == "swap_a0_a2":
        c_eax, c_s1 = a0, a2                       # bug: a0 and a2 swapped
    return ret, c_eax, c_ecx, c_s0, c_s1


def check_case(machine, twin, a0, a1, a2, callee_ret, mutation):
    """Hook FUN_006c77f0 to return `callee_ret` and record its args, call the
    twin, and return (got, want)."""
    addr = twin[0]
    captured = {}

    def hook_fn(e):
        captured["eax"] = e.mu.reg_read(UC_X86_REG_EAX)
        captured["ecx"] = e.mu.reg_read(UC_X86_REG_ECX)
        captured["stack0"] = e.arg(0)              # [esp+4] = table
        captured["stack1"] = e.arg(1)              # [esp+8] = a0
        return callee_ret                         # EAX; nstack=2 passed to .hook()

    machine.hook(CALLEE, hook_fn, 2)
    got_ret = machine.call(addr, a0, a1, a2, limit=100_000)
    want_ret, want_eax, want_ecx, want_s0, want_s1 = want(
        twin, a0, a1, a2, callee_ret, mutation)
    got = (got_ret, captured["eax"], captured["ecx"],
           captured["stack0"], captured["stack1"])
    return got, (want_ret, want_eax, want_ecx, want_s0, want_s1)


def fixed_cases():
    # (a0, a1, a2, callee_ret): distinct non-zero values so each planted defect
    # is caught on the first fixed case.
    return [
        (0x12345678, 0x99999999, 0xABCDEF01, 0xDEADBEEF),
        (0x00000001, 0x00000002, 0x00000003, 0xCAFEBABE),
        (0xFFFFFFFF, 0x80000000, 0x40000000, 0x11111111),
    ]


def random_cases(rng, n):
    return [(rng.getrandbits(32), rng.getrandbits(32), rng.getrandbits(32),
             rng.getrandbits(32)) for _ in range(n)]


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

    for number, (a0, a1, a2, callee_ret) in enumerate(cases):
        for twin in TWINS:
            got, want = check_case(machine, twin, a0, a1, a2, callee_ret, None)
            if got != want:
                raise SystemExit(
                    f"case {number} {twin[1]} a0={a0:#x} a1={a1:#x} "
                    f"a2={a2:#x} got={got} want={want}")
    print(f"ok: {len(cases)} cases of the SOURCE/SBMP.CPP table-call twins "
          f"({len(TWINS)} twin(s))")
    if args.mutation_check:
        for mutation in (
            "wrong_table", "drop_a0", "drop_a2", "drop_a1",
            "drop_return", "swap_a0_a2"):
            first_bad = None
            for number, (a0, a1, a2, callee_ret) in enumerate(cases):
                for twin in TWINS:
                    got, want = check_case(machine, twin, a0, a1, a2,
                                           callee_ret, mutation)
                    if got != want:
                        first_bad = (number, twin[1], a0, a1, got, want)
                        break
                if first_bad is not None:
                    break
            if first_bad is None:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            number, name, a0, a1, got, want = first_bad
            print(
                f"caught {mutation}: case {number} {name} a0={a0:#x} "
                f"a1={a1:#x} got={got} want={want}")


if __name__ == "__main__":
    main()
