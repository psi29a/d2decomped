# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00664ab0 (table_element_pointer) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python table_element_pointer.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00664ab0

FUN_00664ab0 takes an index in ECX and plain-RETs a pointer (measured 2026-12-05).
For an index below 1 it returns the array base read from [0x96d608] plus index *
0x1c, i.e. the index-th 28-byte element of that global table; callers are
FUN_0053f630 and FUN_0053f720, both passing a dword loaded from memory rather than
the loop counter (XrefsTo). For an index of 1 or more it runs the diagnostic block
of assert_caller_address(0x41), FUN_00408a60 on the empty string at DAT_006cc837,
then exits. [0x96d608] is the array table_96d608_free frees. The oracle scripts a
base into that global and checks every returned pointer plus the abort boundary.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x664AB0

MASK32 = 0xFFFFFFFF
STRIDE = 0x1C          # element size: LEA [ECX*8]; SUB ECX; *4 == index * 28
BASE_GLOBAL = 0x96D608
DIAG_STR = 0x6CC837    # the empty string FUN_00408a60 is handed on the abort path


class CaseFailure(Exception):
    pass


class GuardFired(Exception):
    """Raised from the FUN_00408a60 hook: the index reached the diagnostic/exit path."""


def set_base(machine, base):
    machine.w32(BASE_GLOBAL, base & MASK32)
    return base


def arm_guard(machine):
    """Replace the two diagnostic callees so an abort path raises instead of exiting."""
    seen = []
    machine.hook(0x408090, lambda e: (seen.append("assert"), 0)[1], 0)   # assert_caller_address: returns a value, pops nothing

    def diag(e):
        seen.append(("diag", e.arg(0)))
        raise GuardFired()

    machine.hook(0x408A60, diag, 0)                                      # the printer; its ADD ESP cleanup is never reached
    return seen


def call_kind(machine, index):
    """('value', ptr) for an index below 1, ('guard', None) when the diagnostic fires."""
    try:
        eax = machine.call(ADDR, ecx=index) & MASK32
        return "value", eax
    except GuardFired:
        return "guard", None


def check_case(machine, index, base):
    """The model: index < 1 -> base + index * STRIDE; index >= 1 -> the abort path."""
    kind, val = call_kind(machine, index)
    want_kind = "guard" if index >= 1 else "value"
    if kind != want_kind:
        raise CaseFailure(f"index {index}: got {kind}, model says {want_kind}")
    if want_kind == "value":
        want_val = (base + index * STRIDE) & MASK32
        if val != want_val:
            raise CaseFailure(f"index {index}: real returned {val:#x}, model says {want_val:#x}")


def mutated_check(machine, index, base, mutant):
    """One bent expectation; returns a note when the real function disagrees (mutant caught)."""
    kind, val = call_kind(machine, index)
    if mutant == "stride_bent_to_32":                       # element size would be 0x20, not 0x1c
        bent_kind, bent_val = "value", (base + index * 0x20) & MASK32
    elif mutant == "scale_mult_dropped":                     # the *28 factor would collapse to *4
        bent_kind, bent_val = "value", (base + index * 4) & MASK32
    elif mutant == "guard_off_by_one":                       # an index of 1 would be accepted instead of aborting
        bent_kind, bent_val = "value", (base + STRIDE) & MASK32
    else:
        raise ValueError(mutant)
    if kind != bent_kind or (bent_kind == "value" and val != bent_val):
        return f"index {index}: real gave {kind}={val}, bent says {bent_kind}={bent_val}"
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=50)
    parser.add_argument("--seed", type=int, default=20261205)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe
    if exe is None:
        env_var = os.environ.get("D2_GAME_EXE")
        exe = Path(env_var) if env_var else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    arm_guard(machine)
    base = set_base(machine, machine.alloc(0x200))          # a heap block stands in for the real table

    for index in (-3, -2, -1, 0):                           # below 1: distinct pointers on both sides of zero
        check_case(machine, index, base)
    check_case(machine, 1, base)                            # first index that reaches the diagnostic/exit path
    check_case(machine, 7, base)

    # The abort path hands FUN_00408a60 the empty string at DAT_006cc837; catch it there once.
    machine.w32(0x96D608, base & MASK32)
    kind, _ = call_kind(machine, 1)
    if kind != "guard":
        raise CaseFailure(f"index 1 did not reach the diagnostic path (got {kind})")

    rng = random.Random(args.seed)                          # random indices, big/negative included
    for _ in range(args.count):
        b = set_base(machine, machine.alloc(0x100))
        index = rng.choice([-1, -2, 0, rng.randrange(0, 1 << 31), rng.randrange(-(1 << 20), 1 << 20)])
        check_case(machine, index, b)
    print("all scenarios ok")

    if args.mutation_check:
        set_base(machine, base)                            # re-point the global at the fixed base
        cases = [                                           # each mutant needs a case its bend shows up in
            ("stride_bent_to_32", -2),                       # index -2: real base-56, bent base-64
            ("scale_mult_dropped", -3),                      # index -3: real base-84, bent base-12
            ("guard_off_by_one", 1),                          # index 1: real aborts, a bent model returns base+STRIDE
        ]
        for name, index in cases:
            note = mutated_check(machine, index, base, name)
            if not note:
                raise CaseFailure(f"mutant {name} was not caught")
            print(f"mutant {name}: caught — {note}")
        print("mutants ok")


if __name__ == "__main__":
    main()