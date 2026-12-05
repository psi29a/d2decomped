# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00643470 (pair_scale_and_offset) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python pair_scale_and_offset.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00643470

FUN_00643470 is a leaf (XrefsTo found nothing, measured 2026-12-05) and the
smallest member of the small transform family around 0x6432c0..0x6434a0. It
takes four stack arguments (ret 0x10): two ints and two output pointers, with
no branch anywhere:

    *out3 = wrap32((a − b) * 16) − 16      (SHL 4, then an in-memory −0x10)
    *out4 = wrap32((a + b) * 8) + 16      (three adds of the doubled sum, then +0x10)

Everything is mod 2^32 — the shifts and the post-stores wrap like the C++ port
will. The oracle checks both outputs against values built from the two inputs
before the call, with canaries in the output slots so a missing store shows up.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x643470

MASK32 = 0xFFFFFFFF


class CaseFailure(Exception):
    pass


def model_results(a, b):
    """Final *out3 and *out4, computed from the two inputs alone."""
    o3 = ((a - b) * 16 - 16) & MASK32
    o4 = ((a + b) * 8 + 16) & MASK32
    return o3, o4


def scenario(machine):
    p3 = machine.alloc(4)
    p4 = machine.alloc(4)
    machine.w32(p3, 0xC0FFEE03)            # canaries: an unstored slot stands out
    machine.w32(p4, 0xC0FFEE04)
    return p3, p4


def check_case(machine, a, b):
    p3, p4 = scenario(machine)
    want3, want4 = model_results(a, b)     # before the call, from inputs only
    machine.call(ADDR, a & MASK32, b & MASK32, p3, p4)

    diffs = []
    got3 = machine.r32(p3) & MASK32
    got4 = machine.r32(p4) & MASK32
    if got3 != want3:
        diffs.append(f"*out3 {got3:#x}, model says {want3:#x}")
    if got4 != want4:
        diffs.append(f"*out4 {got4:#x}, model says {want4:#x}")
    if diffs:
        raise CaseFailure("; ".join(diffs))


def mutated_results(name, a, b):
    """What a bent model would store; each bend must diverge on some fixed case."""
    o4 = ((a + b) * 8 + 16) & MASK32
    if name == "offsets_swapped":                     # −0x10 on out4, +0x10 on out3
        return ((a - b) * 16 + 16) & MASK32, ((a + b) * 8 - 16) & MASK32
    if name == "scale_of_8_on_out3":                  # the diff path scales by 8 instead of 16
        return (((a - b) * 8 - 16) & MASK32, o4)
    if name == "diff_and_sum_swapped_in_inputs":      # a − b becomes a + b and vice versa
        return ((a + b) * 16 - 16) & MASK32, ((a - b) * 8 + 16) & MASK32
    raise ValueError(name)


def mutated_check(machine, name, a, b):
    p3, p4 = scenario(machine)
    machine.call(ADDR, a & MASK32, b & MASK32, p3, p4)
    got3 = machine.r32(p3) & MASK32
    got4 = machine.r32(p4) & MASK32
    want3, want4 = mutated_results(name, a, b)
    diffs = []
    if got3 != want3:
        diffs.append(f"*out3 {got3:#x} vs bent {want3:#x}")
    if got4 != want4:
        diffs.append(f"*out4 {got4:#x} vs bent {want4:#x}")
    return None if not diffs else "; ".join(diffs)


# Fixed scenarios: zero pair, sign-flipped pairs, and a large magnitude where
# the ×16 scale wraps through 2^32; each bend below diverges on at least one.
FIXED_CASES = [
    (0, 0),                        # both outputs land on the offsets: -16 and +16
    (1, 0),                        # diff 1, sum 1: small asymmetric values
    (-1, 1),                       # negative diff with a positive sum
    (16, 8),                       # clean multiples of the scales
    (268435456, 0),                # diff * 16 wraps mod 2^32 ((2^28)*16 = 2^32 -> 0)
    (-268435457, 268435455),       # large negative diff and sum near the wrap edges
]

# Model defects; each must diverge from the real code on at least one fixed case.
MUTATIONS = [
    ("offsets_swapped", "the −0x10 lands on out4 and the +0x10 on out3"),
    ("scale_of_8_on_out3", "out3 scales by 8 instead of 16"),
    ("diff_and_sum_swapped_in_inputs", "a + b feeds the ×16 path and a − b the ×8 path"),
]


def random_case(rng):
    a = rng.choice((rng.randrange(-(1 << 30), 1 << 30),
                    rng.choice((-1, 0, 1, 16, -16))))
    b = rng.choice((rng.randrange(-(1 << 30), 1 << 30),
                    rng.choice((-1, 0, 1, 8, -8))))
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