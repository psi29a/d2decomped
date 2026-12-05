# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_006432c0 (pair_affine_div_160) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python pair_affine_div_160.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 006432c0

FUN_006432c0 is a leaf (XrefsTo found nothing, measured 2026-12-05) and the
straight-line sibling of pair_project next door in the same region. It takes
two pointers (ret 8), reads both dwords before writing either, then stores:

    X1 = wrap32(2 * b + a);   *a = trunc(X1 / 160)      (C division, toward 0)
    X2 = wrap32(2 * b − a);   *b = trunc(X2 / 160)

and returns the low dword of 0x66666667 × X2 — Ghidra's decompile shows this
as "iVar2 * 0x66666667" off the second quotient, but the disassembly leaves
the IMUL product's low half in EAX for the RET. The wraps and the truncating
division are what the oracle checks; no branch exists to cross.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x6432C0

MAGIC = 0x66666667         # reciprocal constant baked into both IMULs
DIVISOR = 160              # 0xa0; the LEA/SAR/IMUL sequence implements it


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
    """The three results, computed from the two inputs alone."""
    x1 = wrap32_signed(2 * b0 + a0)
    x2 = wrap32_signed(2 * b0 - a0)
    return trunc_div(x1, DIVISOR), trunc_div(x2, DIVISOR), (MAGIC * x2) & 0xFFFFFFFF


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
        diffs.append(f"*a is {machine.r32(pa) & 0xFFFFFFFF:#x}, model says {want_a & 0xFFFFFFFF:#x}")
    if (machine.r32(pb) & 0xFFFFFFFF) != (want_b & 0xFFFFFFFF):
        diffs.append(f"*b is {machine.r32(pb) & 0xFFFFFFFF:#x}, model says {want_b & 0xFFFFFFFF:#x}")
    if got != want_ret:
        diffs.append(f"returned {got:#x}, model says {want_ret:#x}")
    if diffs:
        raise CaseFailure("; ".join(diffs))


def mutated_results(name, a0, b0):
    """What a bent model would produce; each bend must diverge on some fixed case."""
    x1 = wrap32_signed(2 * b0 + a0)
    x2 = wrap32_signed(2 * b0 - a0)
    if name == "dividend_swap":                 # the two sums trade places
        return trunc_div(x2, DIVISOR), trunc_div(x1, DIVISOR), (MAGIC * x1) & 0xFFFFFFFF
    if name == "return_is_quotient":            # the low IMUL word replaced by the quotient
        return trunc_div(x1, DIVISOR), trunc_div(x2, DIVISOR), trunc_div(x2, DIVISOR)
    if name == "floor_instead_of_trunc":        # division toward −inf on negatives
        def flr(v):
            return v // DIVISOR
        return flr(x1), flr(x2), (MAGIC * x2) & 0xFFFFFFFF
    raise ValueError(name)


def mutated_check(machine, name, a0, b0):
    pa, pb = scenario(machine, a0, b0)
    got_ret = machine.call(ADDR, pa, pb) & 0xFFFFFFFF
    got_a = machine.r32(pa) & 0xFFFFFFFF
    got_b = machine.r32(pb) & 0xFFFFFFFF
    want_a, want_b, want_ret = mutated_results(name, a0, b0)
    diffs = []
    if got_a != (want_a & 0xFFFFFFFF):
        diffs.append(f"*a {got_a:#x} vs bent {want_a & 0xFFFFFFFF:#x}")
    if got_b != (want_b & 0xFFFFFFFF):
        diffs.append(f"*b {got_b:#x} vs bent {want_b & 0xFFFFFFFF:#x}")
    if got_ret != (want_ret & 0xFFFFFFFF):
        diffs.append(f"ret {got_ret:#x} vs bent {want_ret & 0xFFFFFFFF:#x}")
    return None if not diffs else "; ".join(diffs)


# Fixed scenarios: sign and magnitude edges, the 32-bit wrap at ±2^31, and
# values where each plausible bend below returns something different.
FIXED_CASES = [
    (0, 0),                        # zero pair; both stores 0, return 0
    (160, 0),                      # X1 = 160 -> 1; X2 = -160 -> -1; swap-bend diverges
    (320, 160),                    # X1 = 800 -> 5; X2 = 0 -> 0; asymmetric magnitudes
    (480, 160),                    # double-a bend: X1' = 800 -> 5 vs real 1120 -> 7
    (-160, 0),                     # negative X1 and positive X2; floor-bend diverges on X1
    (159, 0),                      # X2 = -159: trunc 0 vs floor -1; return = M * -159 low
    (-1, -1),                      # both small negatives
    (0x80000000 & 0xFFFFFFFF, 0),  # a = -2^31: X2 wraps to -2^31 through the LEA
    (1, 1),                        # tiny values; return_is_quotient bend diverges here
]

# Model defects; each must diverge from the real code on at least one fixed case.
MUTATIONS = [
    ("dividend_swap", "the two sums trade sides"),
    ("return_is_quotient", "the return carries the second quotient instead of the IMUL low word"),
    ("floor_instead_of_trunc", "the division floors toward -inf on negatives"),
]


def random_case(rng):
    a0 = rng.choice((rng.randrange(-(1 << 31), 1 << 31),
                     rng.choice((-1, 0, 1, 160, -160, 0x80000000 & 0xFFFFFFFF))))
    b0 = rng.choice((rng.randrange(-(1 << 31), 1 << 31),
                     rng.choice((-1, 0, 1, 160, -160, 0x80000000 & 0xFFFFFFFF))))
    return a0 & 0xFFFFFFFF, b0 & 0xFFFFFFFF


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