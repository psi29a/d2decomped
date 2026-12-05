# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00643400 (pair_sum_div_32_biased) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python pair_sum_div_32_biased.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00643400

FUN_00643400 takes four stack arguments (ret 0x10): two ints and two output
pointers. It stores the sums wrap32(2*b + a) and wrap32(2*b - a) into the two
outputs, then replaces each value in place by its bucket:

    x >= 0 : floor(x / 32)            (the sign-bit trick leaves x unchanged)
    x <  0 : trunc(x / 32) - 1        (the code's add-31-then-subtract-1 idiom)

The only caller is FUN_004760e0 (unnamed, measured 2026-12-05), which passes
*(p1 + 0x24) + p2 and *(p1 + 0x28) + p3 plus two output pointers. The doc row
in frontier-ring.md carries the exact rounding rule; this oracle checks both
slot branches, zero, the multiples of 32 on each side, and the 32-bit wraps of
the sums through the LEA/SUB.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x643400


class CaseFailure(Exception):
    pass


def wrap32_signed(value):
    """Reinterpret the 32-bit LEA result as a signed integer."""
    v = value & 0xFFFFFFFF
    return v - 0x100000000 if v >= 0x80000000 else v


def trunc_div(value, divisor):
    """C integer division: toward zero."""
    q, _r = divmod(abs(value), divisor)
    return -q if value < 0 else q


def bucket(x):
    """The stored value for a sum: floor-div-32, or one less on the negative side."""
    return trunc_div(x, 32) if x >= 0 else trunc_div(x, 32) - 1


def model_results(a, b):
    """Final *out3 and *out4, computed from the two inputs alone."""
    x1 = wrap32_signed(2 * b + a)
    x2 = wrap32_signed(2 * b - a)
    return bucket(x1), bucket(x2)


def scenario(machine, a, b):
    p3 = machine.alloc(4)
    p4 = machine.alloc(4)
    # canaries so a slot the code never wrote would stand out
    machine.w32(p3, 0xC0FFEE01)
    machine.w32(p4, 0xC0FFEE02)
    return p3, p4


def check_case(machine, a, b):
    p3, p4 = scenario(machine, a, b)
    want3, want4 = model_results(a, b)             # before the call, from inputs only
    machine.call(ADDR, a & 0xFFFFFFFF, b & 0xFFFFFFFF, p3, p4)

    diffs = []
    got3 = machine.r32(p3) & 0xFFFFFFFF
    got4 = machine.r32(p4) & 0xFFFFFFFF
    if got3 != (want3 & 0xFFFFFFFF):
        diffs.append(f"*out3 {got3:#x}, model says {want3 & 0xFFFFFFFF:#x}")
    if got4 != (want4 & 0xFFFFFFFF):
        diffs.append(f"*out4 {got4:#x}, model says {want4 & 0xFFFFFFFF:#x}")
    if diffs:
        raise CaseFailure("; ".join(diffs))


def mutated_results(name, a, b):
    """What a bent model would store; each bend must diverge on some fixed case."""
    x1 = wrap32_signed(2 * b + a)
    x2 = wrap32_signed(2 * b - a)
    if name == "neg_branch_omits_minus_one":       # negatives bucket as plain trunc
        return (trunc_div(x1, 32), trunc_div(x2, 32))
    if name == "zero_takes_the_negative_path":     # only strictly-positive keeps the +path
        def bnd(v):
            return trunc_div(v, 32) - 1 if v <= 0 else trunc_div(v, 32)
        return (bnd(x1), bnd(x2))
    if name == "divisor_bent_to_31":               # /31 instead of /32 on the positive side
        def bnd(v):
            if v >= 0:
                return trunc_div(v, 31)
            return trunc_div(v, 32) - 1
        return (bnd(x1), bnd(x2))
    raise ValueError(name)


def mutated_check(machine, name, a, b):
    p3, p4 = scenario(machine, a, b)
    machine.call(ADDR, a & 0xFFFFFFFF, b & 0xFFFFFFFF, p3, p4)
    got3 = machine.r32(p3) & 0xFFFFFFFF
    got4 = machine.r32(p4) & 0xFFFFFFFF
    want3, want4 = mutated_results(name, a, b)
    diffs = []
    if got3 != (want3 & 0xFFFFFFFF):
        diffs.append(f"*out3 {got3:#x} vs bent {want3 & 0xFFFFFFFF:#x}")
    if got4 != (want4 & 0xFFFFFFFF):
        diffs.append(f"*out4 {got4:#x} vs bent {want4 & 0xFFFFFFFF:#x}")
    return None if not diffs else "; ".join(diffs)


# Fixed scenarios: each slot's branch, zero, the 32-boundaries on both sides,
# sums that diverge when swapped or bucketed differently.
FIXED_CASES = [
    (0, 0),                        # both sums 0: positive path gives 0, not -1
    (31, 0),                       # x1 = 31 -> 0; /31 bend would give 1
    (32, 0),                       # x1 = 32 -> 1; boundary at the start of a bucket
    (-1, 0),                       # x1 = -1 -> -1 (trunc 0 minus one)
    (-32, 0),                      # x1 = -32 -> -2; negative-side boundary
    (-33, 0),                      # x1 = -33 -> -2 under both readings, keeps edges honest
    (160, 0),                      # x1 = 160 -> 5, x2 = -160 -> -6? check: trunc(-5)-1 = -6
    (-2147483648, -2147483648),    # sums wrap through the LEA: 2*b == 0 mod 2^32
    (100, 100),                    # x1 = 300 -> 9, x2 = 100 -> 3; asymmetric magnitudes
]

# Model defects; each must diverge from the real code on at least one fixed case.
MUTATIONS = [
    ("neg_branch_omits_minus_one", "the negative sums keep trunc(x/32) with no -1"),
    ("zero_takes_the_negative_path", "x == 0 buckets through the negative branch"),
    ("divisor_bent_to_31", "the positive side divides by 31 instead of 32"),
]


def random_case(rng):
    # keep values signed; check_case/mutated_check mask at the push
    a = rng.choice((rng.randrange(-(1 << 31), 1 << 31),
                    rng.choice((-1, 0, 1, 31, 32, -31, -32))))
    b = rng.choice((rng.randrange(-(1 << 31), 1 << 31),
                    rng.choice((-1, 0, 1, 16, -16))))
    return a, b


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
    rng = random.Random(args.seed)
    cases = list(FIXED_CASES)
    while len(cases) < args.count:
        cases.append(random_case(rng))

    for case_index, (a, b) in enumerate(cases):
        try:
            check_case(machine, a, b)
        except CaseFailure as e:
            raise SystemExit(f"case {case_index}: FAIL: {e}") from None
    print(f"{len(cases)} cases ok")

    if not args.mutation_check:
        return

    uncaught = []
    for name, _ in MUTATIONS:
        caught_at = None
        for case_index, (a, b) in enumerate(FIXED_CASES):
            if mutated_check(machine, name, a, b) is not None:
                caught_at = case_index
                break
        if caught_at is None:
            print(f"mutant {name}: NOT CAUGHT")
            uncaught.append(name)
        else:
            print(f"mutant {name}: caught by fixed case {caught_at}")

    if uncaught:
        raise SystemExit(f"mutants not caught: {', '.join(uncaught)}")


if __name__ == "__main__":
    main()