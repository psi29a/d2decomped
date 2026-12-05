# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_006434c0 (pair_div_5_signed_bias) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python pair_div_5_signed_bias.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 006434c0

FUN_006434c0 is a leaf (XrefsTo found nothing, measured 2026-12-05) and the
divisor-5 twin of pair_sum_div_32_biased next door. Four stack arguments
(ret 0x10): *out3 gets f(a) and *out4 gets f(b), with

    f(x) = trunc(x / 5)            for x >= 0   (the magic multiply's floor)
    f(x) = trunc(x / 5) - 1        for x <  0   (an explicit ADD EAX, -1 branch)

The negative rule was confirmed by probing −4, −5, −9, −10 and both ±2^31−1
neighbors through the real function before this model was written. The oracle
scripts canary-filled outputs, builds expectations from the inputs before the
call, and covers every multiple of 5 on both sides plus the zero boundary.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x6434C0

MASK32 = 0xFFFFFFFF


class CaseFailure(Exception):
    pass


def trunc_div(value, divisor):
    """C integer division: toward zero."""
    q, _r = divmod(abs(value), divisor)
    return -q if value < 0 else q


def bucket(x):
    """f(x): the stored value for one input."""
    return trunc_div(x, 5) if x >= 0 else trunc_div(x, 5) - 1


def model_results(a, b):
    """Final *out3 and *out4, computed from the two inputs alone."""
    return bucket(a), bucket(b)


def scenario(machine):
    p3 = machine.alloc(4)
    p4 = machine.alloc(4)
    machine.w32(p3, 0xC0FFEE07)            # canaries: an unstored slot stands out
    machine.w32(p4, 0xC0FFEE08)
    return p3, p4


def check_case(machine, a, b):
    p3, p4 = scenario(machine)
    want3, want4 = model_results(a, b)     # before the call, from inputs only
    machine.call(ADDR, a & MASK32, b & MASK32, p3, p4)

    diffs = []
    got3 = machine.r32(p3) & MASK32
    got4 = machine.r32(p4) & MASK32
    if got3 != (want3 & MASK32):
        diffs.append(f"*out3 {got3:#x}, model says {want3 & MASK32:#x}")
    if got4 != (want4 & MASK32):
        diffs.append(f"*out4 {got4:#x}, model says {want4 & MASK32:#x}")
    if diffs:
        raise CaseFailure("; ".join(diffs))


def mutated_results(name, a, b):
    """What a bent model would store; each bend must diverge on some fixed case."""
    if name == "neg_branch_omits_minus_one":           # negatives keep plain trunc
        return trunc_div(a, 5), trunc_div(b, 5)
    if name == "zero_takes_the_negative_path":         # x == 0 buckets as -1 too
        def bnd(v):
            return trunc_div(v, 5) - 1 if v <= 0 else trunc_div(v, 5)
        return bnd(a), bnd(b)
    if name == "positive_divisor_bent_to_4":           # the non-negative side divides by 4
        def bnd(v):
            return trunc_div(v, 4) if v >= 0 else bucket(v)
        return bnd(a), bnd(b)
    raise ValueError(name)


def mutated_check(machine, name, a, b):
    p3, p4 = scenario(machine)
    machine.call(ADDR, a & MASK32, b & MASK32, p3, p4)
    got3 = machine.r32(p3) & MASK32
    got4 = machine.r32(p4) & MASK32
    want3, want4 = mutated_results(name, a, b)
    diffs = []
    if got3 != (want3 & MASK32):
        diffs.append(f"*out3 {got3:#x} vs bent {want3 & MASK32:#x}")
    if got4 != (want4 & MASK32):
        diffs.append(f"*out4 {got4:#x} vs bent {want4 & MASK32:#x}")
    return None if not diffs else "; ".join(diffs)


# Fixed scenarios: the zero boundary, multiples of 5 on both sides with their
# neighbours, and values where a divisor or sign bend cannot hide.
FIXED_CASES = [
    (0, 0),                        # zero keeps trunc (0) instead of -1
    (4, -4),                       # just below the first multiple on each side: 0 and -1
    (5, -5),                       # exact multiples: 1 and -2
    (8, -9),                       # nonzero remainders; /4 bend diverges at 8 (2 vs 1)
    (-1, 1),                       # asymmetric small pair so a swap also shows
    (-2147483648, 2147483647),     # the extremes of the signed range
    (7, -6),                       # both negative-path buckets land on -2 here
]

# Model defects; each must diverge from the real code on at least one fixed case.
MUTATIONS = [
    ("neg_branch_omits_minus_one", "the negative inputs keep trunc(x/5) with no -1"),
    ("zero_takes_the_negative_path", "x == 0 buckets through the negative branch"),
    ("positive_divisor_bent_to_4", "the non-negative side divides by 4 instead of 5"),
]


def random_case(rng):
    a = rng.choice((rng.randrange(-(1 << 31), 1 << 31),
                    rng.choice((-5, -4, -1, 0, 1, 4, 5))))
    b = rng.choice((rng.randrange(-(1 << 31), 1 << 31),
                    rng.choice((-5, -4, -1, 0, 1, 4, 5))))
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