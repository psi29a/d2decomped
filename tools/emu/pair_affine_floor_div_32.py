# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00643510 (pair_affine_floor_div_32) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python pair_affine_floor_div_32.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00643510

FUN_00643510 is a straight-line member of the small transform family around
FUN_006432c0 (pair_affine_div_160). It takes two pointers (ret 8), reads both
dwords before writing either, and stores in place:

    s1 = wrap32(2 * b + a);   *pa = floor(s1 / 32)      (arithmetic shift — floors)
    s2 = wrap32(2 * b - a);   *pb = floor(s2 / 32)

with a = *pa and b = *pb. EAX is left holding the second quotient at the RET;
the three callers (FUN_0045aff0, FUN_00476bc0 and FUN_004da350, the per-tick
step gfx.md documents) read the stored values back and ignore the return. The
SAR-by-5 floor — versus the truncating magic divide of the 160 sibling — and
the wraps are what the oracle checks; no branch exists to cross.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x643510


class CaseFailure(Exception):
    pass


def wrap32_signed(value):
    """Reinterpret the 32-bit register result as a signed integer."""
    v = value & 0xFFFFFFFF
    return v - 0x100000000 if v >= 0x80000000 else v


def trunc_div(value, divisor):
    """C integer division: toward zero, whatever the sign."""
    q, _r = divmod(abs(value), divisor)
    return -q if value < 0 else q


def model_results(a0, b0):
    """(*pa, *pb, EAX at RET), computed from the two inputs alone."""
    s1 = wrap32_signed(2 * b0 + a0)
    s2 = wrap32_signed(2 * b0 - a0)
    o1 = s1 >> 5                      # Python floors negative shifts, like SAR
    o2 = s2 >> 5
    return o1, o2, o2


def scenario(machine, a0, b0):
    pa = machine.alloc(4)
    pb = machine.alloc(4)
    machine.w32(pa, a0 & 0xFFFFFFFF)
    machine.w32(pb, b0 & 0xFFFFFFFF)
    return pa, pb


def check_case(machine, a0, b0):
    pa, pb = scenario(machine, a0, b0)
    want_a, want_b, want_ret = model_results(a0, b0)   # before the call, from inputs only
    got = machine.call(ADDR, pa, pb) & 0xFFFFFFFF

    diffs = []
    if (machine.r32(pa) & 0xFFFFFFFF) != (want_a & 0xFFFFFFFF):
        diffs.append(f"*pa is {machine.r32(pa) & 0xFFFFFFFF:#x}, model says {want_a & 0xFFFFFFFF:#x}")
    if (machine.r32(pb) & 0xFFFFFFFF) != (want_b & 0xFFFFFFFF):
        diffs.append(f"*pb is {machine.r32(pb) & 0xFFFFFFFF:#x}, model says {want_b & 0xFFFFFFFF:#x}")
    if got != (want_ret & 0xFFFFFFFF):
        diffs.append(f"returned {got:#x}, model says {want_ret & 0xFFFFFFFF:#x}")
    if diffs:
        raise CaseFailure("; ".join(diffs))


def mutated_results(name, a0, b0):
    """What a bent model would produce; each bend must diverge on some fixed case."""
    s1 = wrap32_signed(2 * b0 + a0)
    s2 = wrap32_signed(2 * b0 - a0)
    if name == "trunc_instead_of_floor":              # C division on the negatives
        return trunc_div(s1, 32), trunc_div(s2, 32), trunc_div(s2, 32)
    if name == "dividend_swap":                       # the two results trade slots
        o1, o2, _ = model_results(a0, b0)
        return o2, o1, o1
    if name == "doubling_dropped_first_sum":          # s1 built from b instead of 2b
        d1 = wrap32_signed(b0 + a0)
        o1 = d1 >> 5
        o2 = s2 >> 5
        return o1, o2, o2
    if name == "target_swap":                         # *pa and *pb receive each other's result
        o1, o2, _ = model_results(a0, b0)
        return o2, o1, o2
    raise ValueError(name)


def mutated_check(machine, name, a0, b0):
    pa, pb = scenario(machine, a0, b0)
    got_ret = machine.call(ADDR, pa, pb) & 0xFFFFFFFF
    got_a = machine.r32(pa) & 0xFFFFFFFF
    got_b = machine.r32(pb) & 0xFFFFFFFF
    want_a, want_b, want_ret = mutated_results(name, a0, b0)
    diffs = []
    if got_a != (want_a & 0xFFFFFFFF):
        diffs.append(f"*pa {got_a:#x} vs bent {want_a & 0xFFFFFFFF:#x}")
    if got_b != (want_b & 0xFFFFFFFF):
        diffs.append(f"*pb {got_b:#x} vs bent {want_b & 0xFFFFFFFF:#x}")
    if got_ret != (want_ret & 0xFFFFFFFF):
        diffs.append(f"ret {got_ret:#x} vs bent {want_ret & 0xFFFFFFFF:#x}")
    return None if not diffs else "; ".join(diffs)


# Fixed scenarios: sign and magnitude edges around the divisor, values where
# each plausible bend below returns something different, and the ±2^31 wraps.
FIXED_CASES = [
    (0, 0),                        # zero pair; all three results 0
    (-33, 0),                      # s1 = -33: floor -2 vs trunc -1 on *pa
    (64, 0),                       # s1 = 64 -> 2, s2 = -64 -> -2; slot swaps diverge
    (0, 40),                       # doubling bend: 80 >> 5 = 2 vs 40 >> 5 = 1 on *pa
    (32, -16),                     # both sums negative remainders
    (-1, 1),                       # small asymmetric pair; s1 = 1, s2 = 3
    (2147483647, -2147483648),     # the extremes of the signed range through the wrap
]

# Model defects; each must diverge from the real code on at least one fixed case.
MUTATIONS = [
    ("trunc_instead_of_floor", "the division truncates toward zero instead of flooring"),
    ("dividend_swap", "the two results trade slots"),
    ("doubling_dropped_first_sum", "the first sum doubles b into nothing"),
    ("target_swap", "*pa and *pb receive each other's result"),
]


def random_case(rng):
    a0 = rng.choice((rng.randrange(-(1 << 31), 1 << 31),
                     rng.choice((-1, 0, 1, 32, -32, -33, 0x80000000 & 0xFFFFFFFF))))
    b0 = rng.choice((rng.randrange(-(1 << 31), 1 << 31),
                     rng.choice((-1, 0, 1, 16, -16, 40, 2147483647))))
    return a0 & 0xFFFFFFFF, b0 & 0xFFFFFFFF


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=50)
    parser.add_argument("--seed", type=int, default=20261213)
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

    for case_index, (a0, b0) in enumerate(cases):
        try:
            check_case(machine, a0 & 0xFFFFFFFF, b0 & 0xFFFFFFFF)
        except CaseFailure as e:
            raise SystemExit(f"case {case_index}: FAIL: {e}") from None
    print(f"{len(cases)} cases ok")

    if not args.mutation_check:
        return

    uncaught = []
    for name, _ in MUTATIONS:
        caught_at = None
        for case_index, (a0, b0) in enumerate(FIXED_CASES):
            if mutated_check(machine, name, a0 & 0xFFFFFFFF, b0 & 0xFFFFFFFF) is not None:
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