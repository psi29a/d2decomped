# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00648020 (step_table_transposed_pair) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python step_table_transposed_pair.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00648020

FUN_00648020 is a leaf (XrefsTo found nothing, measured 2026-12-05) in the path
region whose neighbour FUN_00648050 names the dword array at 0x6eb490 as the
step table. It reads EAX and ECX plus one stack pointer (ret 4), with a third
output pointer expected in ESI — an incoming register this oracle supplies
through emu's regs argument:

    *ESI        = STEPTBL[9*i + j]        (ECX + 9*EAX, then the dword read)
    *[ebp+8]    = STEPTBL[i + 9*j]        (the second LEA/ADD pair)

The step table is scripted with a position-dependent pattern so any wrong
index, stride or base shows up as a different value. There is no branch; the
oracle also checks that the table region survives untouched.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x648020

TABLE = 0x6EB490          # the step table (absolute dword array), scripted below
SPAN = 512                # entries around index 0 the test may touch, both signs
MASK32 = 0xFFFFFFFF


class CaseFailure(Exception):
    pass


def pattern(idx):
    """A deterministic per-entry value; distinct enough to expose any wrong index."""
    return (idx * 2654435761 + 12345) & MASK32


def scenario_table(machine):
    """Fill [TABLE - SPAN*4, TABLE + (SPAN+1)*4) with the pattern."""
    lo = -SPAN
    machine.mu.mem_write(TABLE + lo * 4,
                          b"".join((pattern(lo + k) & MASK32).to_bytes(4, "little")
                                   for k in range(2 * SPAN + 2)))
    return TABLE + lo * 4, (2 * SPAN + 2) * 4


def model_results(i, j):
    """The two dwords the function must store, from the pattern."""
    return pattern(9 * i + j), pattern(i + 9 * j)


def check_case(machine, i, j):
    table_base, span = scenario_table(machine)
    snapshot = bytes(machine.read(table_base, span))
    p1 = machine.alloc(4)                       # ESI: first output
    p2 = machine.alloc(4)                       # stack arg: second output
    machine.w32(p1, 0xDEADBEEF)
    machine.w32(p2, 0xFEEDFACE)
    want1, want2 = model_results(i, j)          # before the call

    machine.call(ADDR, p2, ecx=j, regs={"EAX": i, "ESI": p1})

    diffs = []
    got1 = machine.r32(p1) & MASK32
    got2 = machine.r32(p2) & MASK32
    if got1 != want1:
        diffs.append(f"*esi {got1:#x}, model says {want1:#x}")
    if got2 != want2:
        diffs.append(f"*stack {got2:#x}, model says {want2:#x}")
    if bytes(machine.read(table_base, span)) != snapshot:
        diffs.append("the step table region was modified")
    if diffs:
        raise CaseFailure("; ".join(diffs))


def mutated_check(machine, name, i, j):
    """One bent-expectation run against the real function; mismatch or None."""
    table_base, span = scenario_table(machine)
    p1 = machine.alloc(4)
    p2 = machine.alloc(4)
    machine.call(ADDR, p2, ecx=j, regs={"EAX": i, "ESI": p1})
    got1 = machine.r32(p1) & MASK32
    got2 = machine.r32(p2) & MASK32

    if name == "destinations_swapped":              # the transposed read lands in the other slot
        want1, want2 = model_results(j, i)          # which equals swapping the index roles
    elif name == "stride_bent_to_8":                # 9 becomes 8 in both LEAs
        want1 = pattern(8 * i + j)
        want2 = pattern(i + 8 * j)
    elif name == "table_base_shifted_one_entry":    # reads start one entry late
        want1 = pattern(9 * i + j + 1)
        want2 = pattern(i + 9 * j + 1)
    else:
        raise ValueError(name)
    diffs = []
    if got1 != (want1 & MASK32):
        diffs.append(f"*esi {got1:#x} vs bent {want1 & MASK32:#x}")
    if got2 != (want2 & MASK32):
        diffs.append(f"*stack {got2:#x} vs bent {want2 & MASK32:#x}")
    return None if not diffs else "; ".join(diffs)


# Fixed scenarios: asymmetric pairs so the transposition shows, stride cases
# and base shifts that move every value.
FIXED_CASES = [
    (0, 0),                        # both reads at index 0
    (1, 0),                        # TABLE[9] vs TABLE[1]: roles clearly different
    (0, 1),                        # the mirror image of the previous case
    (2, 3),                        # interior indices on both sides
    (-1, -2),                      # negative indices read below the table base
    (7, -5),                       # mixed signs crossing zero
]

# Model defects; each must diverge from the real code on at least one fixed case.
MUTATIONS = [
    ("destinations_swapped", "the two transposed reads trade output slots"),
    ("stride_bent_to_8", "the 9 in both LEAs becomes 8"),
    ("table_base_shifted_one_entry", "every read starts one entry late in the table"),
]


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
        # both reads stay inside the scripted span: |9*i + j| and |i + 9*j| <= 500 < SPAN
        i = rng.randrange(-50, 51)
        j = rng.randrange(-50, 51)
        cases.append((i, j))

    for case_index, (i, j) in enumerate(cases):
        try:
            check_case(machine, i, j)
        except CaseFailure as e:
            raise SystemExit(f"case {case_index}: FAIL: {e}") from None
    print(f"{len(cases)} cases ok")

    if not args.mutation_check:
        return

    uncaught = []
    for name, _ in MUTATIONS:
        caught_at = None
        for case_index, (i, j) in enumerate(FIXED_CASES):
            if mutated_check(machine, name, i, j) is not None:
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