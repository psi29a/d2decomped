# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_006434a0 (pair_scaled_by_5) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python pair_scaled_by_5.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 006434a0

FUN_006434a0 is a leaf (XrefsTo found nothing, measured 2026-12-05) in the same
small transform neighbourhood as pair_project and its relatives. Four stack
arguments (ret 0x10), no branch: *out3 gets wrap32(a * 5) via LEA [eax+eax*4],
*out4 gets wrap32(b * 5) the same way. The oracle scripts canary-filled output
slots, compares both against values built from the inputs before the call, and
includes the full unsigned range edges where ×5 wraps through 2^32.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x6434A0

MASK32 = 0xFFFFFFFF


class CaseFailure(Exception):
    pass


def model_results(a, b):
    """Final *out3 and *out4, computed from the two inputs alone."""
    return (a * 5) & MASK32, (b * 5) & MASK32


def scenario(machine):
    p3 = machine.alloc(4)
    p4 = machine.alloc(4)
    machine.w32(p3, 0xC0FFEE05)            # canaries: an unstored slot stands out
    machine.w32(p4, 0xC0FFEE06)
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
    if name == "scale_of_4":                       # LEA [eax+eax*3] instead of *4
        return (a * 4) & MASK32, (b * 4) & MASK32
    if name == "outputs_swapped":                  # a feeds out4 and b feeds out3
        return (b * 5) & MASK32, (a * 5) & MASK32
    if name == "add_only_no_double":               # plain copies instead of ×5
        return a & MASK32, b & MASK32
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


# Fixed scenarios: zero, asymmetric small values, and inputs where ×5 wraps.
FIXED_CASES = [
    (0, 0),                        # both outputs zero; a copy-bend would still pass here
    (1, -1),                       # distinct signs so a swap diverges
    (858993459, 0),                # (2^29 + 3) * 5 wraps through 2^32
    (-1073741824, 1073741823),     # the extremes on both sides of zero
    (3, 3),                        # equal values: the scale bends still move both outputs
]

# Model defects; each must diverge from the real code on at least one fixed case.
MUTATIONS = [
    ("scale_of_4", "the LEA multiplies by 3 (×4 total) instead of 4 (×5)"),
    ("outputs_swapped", "a lands in *out4 and b in *out3"),
    ("add_only_no_double", "the inputs are copied instead of scaled"),
]


def random_case(rng):
    a = rng.randrange(-(1 << 31), 1 << 31)
    b = rng.randrange(-(1 << 31), 1 << 31)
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