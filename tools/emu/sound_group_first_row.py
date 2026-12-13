# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00481890 (sound_group_first_row) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python sound_group_first_row.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00481890

FUN_00481890 is the row-field getter next to d2d_sound_row (0x481860), over
the Sounds.txt records at DAT_007bc9a0 with their count at DAT_007bc9a4:

    no table:            0
    index out of range:  the dword at absolute address 0x60   (null dereference,
                         as sound.md reads it — "an invalid index or absent
                         table leads to a null dereference, not a default")
    valid index:         the dword at DAT_007bc9a0 + index * 0x8e + 0x60,
                         which sound.md documents as the group's first row

The invalid-index path is the only surprise: real code reads [0x60] with ECX
zeroed. The oracle maps the low page and plants a sentinel dword there so the
path runs instead of faulting; every other result comes from synthetic rows.
Callers include sounds_stop_52_71 / sounds_stop_72_201 (names.tsv).
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x481890
TABLE = 0x7BC9A0              # DAT_007bc9a0: the Sounds.txt record table pointer
COUNT = 0x7BC9A4              # DAT_007bc9a4: its record count
STRIDE = 0x8E                 # the record size music.md documents
FIELD = 0x60                  # the group's first row, per sound.md's loader field list
NEIGHBOR = 0x5C               # Block 3; bent to catch a wrong field offset
LOW_PAGE = 0x1000             # one mapped page at absolute 0, holding the sentinel
SENTINEL = 0xDEADBEEF         # what the invalid-index path must return
DIVERGED = 0xD1FF3D0C         # bent answer for mutants that predict an arbitrary value


class CaseFailure(Exception):
    pass


def model_results(rows, count, index):
    """The dword EAX ends with, computed from the case setup alone."""
    if rows is None:
        return 0
    if index < 0 or index >= count:
        return SENTINEL       # real code reads [0x60]; the low page holds it
    return rows[index] & 0xFFFFFFFF


def scenario(machine, rows, count):
    """Point the globals at synthetic rows; return their base (None if absent)."""
    machine.w32(TABLE, 0)
    machine.w32(COUNT, 0)
    if rows is None:
        return None
    base = machine.alloc(STRIDE * count)
    for index, value in enumerate(rows):
        machine.w32(base + index * STRIDE + FIELD, value & 0xFFFFFFFF)
        machine.w32(base + index * STRIDE + NEIGHBOR, (value ^ 0x5A5A_A5A5) & 0xFFFFFFFF)
    machine.w32(TABLE, base)
    machine.w32(COUNT, count)
    return base


def check_case(machine, rows, count, index):
    scenario(machine, rows, count)
    want = model_results(rows, count, index)
    got = machine.call(ADDR, ecx=index & 0xFFFFFFFF) & 0xFFFFFFFF
    if got != (want & 0xFFFFFFFF):
        raise CaseFailure(f"index {index} over {count} rows: got {got:#x}, model says {want & 0xFFFFFFFF:#x}")


def mutated_result(name, base, rows, count, index):
    """What a bent model would answer, or None when the bend does not apply."""
    if rows is None:
        return None
    valid = 0 <= index < count
    if name == "out_of_range_returns_zero":          # the null-deref read answered as 0
        if index < 0 or index >= count:
            return 0
        return None
    if name == "upper_bound_off_by_one":             # JGE becomes JG: index == count in range
        return DIVERGED if index == count else None
    if name == "signed_check_dropped":               # negatives pass the JL guard
        return DIVERGED if index < 0 else None
    if name == "field_at_neighbor_offset":           # reads Block 3 (+0x5c) instead of +0x60
        return (rows[index] ^ 0x5A5A_A5A5) & 0xFFFFFFFF if valid else None
    if name == "row_pointer_returned":               # forgot the field dereference
        return (base + index * STRIDE) & 0xFFFFFFFF if valid else None
    raise ValueError(name)


def mutated_check(machine, name, base, rows, count, index):
    """Run the real code; report a divergence from the bent model's answer."""
    got = machine.call(ADDR, ecx=index & 0xFFFFFFFF) & 0xFFFFFFFF
    want = mutated_result(name, base, rows, count, index)
    return None if want is None or got == (want & 0xFFFFFFFF) else f"index {index}: got {got:#x} vs bent {want & 0xFFFFFFFF:#x}"


# Fixed scenarios: valid indices over three rows with distinct field values,
# both invalid ends of the signed range, and the absent table. Each bend below
# must diverge from at least one of them.
FIXED_CASES = [
    ((11, 22, 33), 3, 0),      # valid row 0; field/pointer bends read distinct bytes here
    ((7, 8, 9), 3, 2),         # valid last row; upper-bound bend starts at index 3
    ((11, 22, 33), 3, 3),      # one past the count: real reads the sentinel
    ((11, 22, 33), 3, -1),     # negative: real reads the sentinel; signed-check bend diverges
    ((7, 8, 9), 3, 100),       # far past the count
    (None, 0, 0),              # absent table: 0 for any index
]

# Model defects; each must diverge from the real code on at least one fixed case.
MUTATIONS = [
    ("out_of_range_returns_zero", "the null-deref read is answered as 0"),
    ("upper_bound_off_by_one", "index == count passes the bound check"),
    ("signed_check_dropped", "a negative index reaches the row arithmetic"),
    ("field_at_neighbor_offset", "the getter reads Block 3 (+0x5c) instead of +0x60"),
    ("row_pointer_returned", "the field dereference is missing"),
]


def random_case(rng):
    count = rng.randrange(1, 8)
    rows = tuple(rng.randrange(0x1000, 0xF0000000) for _ in range(count))
    index = rng.choice((rng.randrange(-2, count + 3), rng.randrange(0, count)))
    return (rows if rng.random() < 0.9 else None), count, index


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=60)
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
    machine.mu.mem_map(0, LOW_PAGE)          # the invalid-index path reads [0x60] for real
    machine.w32(0x60, SENTINEL)

    rng = random.Random(args.seed)
    cases = list(FIXED_CASES)
    while len(cases) < args.count:
        cases.append(random_case(rng))

    for case_index, (rows, count, index) in enumerate(cases):
        try:
            check_case(machine, rows, count, index)
        except CaseFailure as e:
            raise SystemExit(f"case {case_index}: FAIL: {e}") from None
    print(f"{len(cases)} cases ok")

    if not args.mutation_check:
        return

    uncaught = []
    for name, _ in MUTATIONS:
        caught_at = None
        for case_index, (rows, count, index) in enumerate(FIXED_CASES):
            base = scenario(machine, rows, count)   # re-arm so each bend sees a fresh table
            try:
                difference = mutated_check(machine, name, base, rows, count, index)
            except CaseFailure as e:
                raise SystemExit(f"case {case_index}: FAIL: {e}") from None
            if difference is not None:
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