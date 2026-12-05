# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00526490 (ascii_casefold_equal) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python ascii_casefold_equal.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00526490

FUN_00526490 is the case-folded wide-character equality test beside the
code-page converters of UNISYS.CPP (stubs.md lists it as the case-folded
16-bit search helper using the table at 0x730578). It takes two stack words
and returns one or zero in EAX, plain RET with a 0x8 cleanup. XrefsTo finds no
callers (measured 2026-12-05), so this is a leaf the port will meet when the
text search helpers are ported.

The table at 0x730578 maps Latin-1 characters to their uppercase form:
a-z -> A-Z, plus the cp1252 specials 0x9a -> 0x8a and 0x9c -> 0x8c and the
accented range e0..fe -> c0..de with the single oddity that 0xff maps to 0x9f.
An operand below 0x100 is replaced by its table entry before comparing; two
operands at or above 0x100 compare raw.

The oracle reads the real table once and compares the real code against an
independent model on fixed pairs (both foldings, both orderings, the 0xff
quirk, a bound wrap case and high exact matches) plus random pairs across the
whole word range. `--mutation-check` plants one defect in the model per run;
every mutant must be caught by a fixed pair.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x526490

TABLE = 0x730578            # cp1252 uppercase map, u16 entries
ENTRIES = 0x100


class CaseFailure(Exception):
    pass


def read_table(machine):
    return [int.from_bytes(machine.read(TABLE + i * 2, 2), "little") for i in range(ENTRIES)]


def model(table, c1, c2, mutation=None):
    """Independent Python mirror of FUN_00526490. `mutation` plants one defect;
    the real code must not match it."""
    def fold(x):
        if x < 0x100 or (mutation == "threshold_le" and x == 0x100):
            index = (x + 1) & 0xFF if mutation == "off_by_one_index" else (x & 0xFF if mutation == "threshold_le" else x)
            return table[index]
        return x

    a = c1
    b = c2
    if mutation != "no_fold_first":
        a = fold(c1)
    if mutation != "fold_second_never":
        b = fold(c2)
    result = int(a == b)
    return 1 - result if mutation == "result_inverted" else result


def run_real(machine, c1, c2):
    """Run the real FUN_00526490 over two stack words; returns EAX."""
    return machine.call(ADDR, c1 & 0xFFFF, c2 & 0xFFFF, limit=10_000) & 0xFFFFFFFF


def compare(machine, table, pair, mutation):
    """One pair through the real code and the model (optionally defective)."""
    c1, c2 = pair
    got_ret = run_real(machine, c1, c2)
    want_ret = model(table, c1, c2, mutation=mutation)
    if got_ret != want_ret:
        raise CaseFailure(f"({c1:#x},{c2:#x}): return = {got_ret}, want {want_ret}")


FIXED_CASES = [
    (0x61, 0x41),          # 'a' vs 'A': both fold to the same entry
    (0x41, 0x61),          # reversed order, still equal after folding
    (0x7a, 0x5a),          # 'z' vs 'Z': catches an off-by-one table index
    (0xff, 0x9f),          # the cp1252 quirk entry maps onto identity at 0x9f
    (0x00, 0x100),         # first operand folds to zero, second stays raw
    (0x4e2, 0x4e2),        # both above the threshold: exact match
    (0x61, 0x62),          # folded but unequal letters
]

MUTATIONS = [
    "no_fold_first",       # first operand compared raw
    "fold_second_never",   # second operand compared raw
    "off_by_one_index",    # table index shifted by one
    "threshold_le",        # 0x100 folded too, through a wrapped index
    "result_inverted",     # truth of the comparison flipped
]


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=7)
    parser.add_argument("--count", type=int, default=300)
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
    table = read_table(machine)

    rng = random.Random(args.seed)
    cases = list(FIXED_CASES)
    while len(cases) < args.count:
        # Bias toward the interesting zones: around 0x100 and inside the table.
        if rng.random() < 0.5:
            cases.append((rng.randrange(ENTRIES), rng.choice([rng.randrange(0, 0x120), rng.randrange(0xFFFF)])))
        else:
            cases.append((rng.randrange(0x10000), rng.randrange(0x10000)))

    for case_index, pair in enumerate(cases):
        try:
            compare(machine, table, pair, None)
        except CaseFailure as e:
            raise SystemExit(f"case {case_index}: FAIL: {e}") from None
    print(f"{len(cases)} cases ok")
    if not args.mutation_check:
        return

    uncaught = []
    for mutation in MUTATIONS:
        caught_at = None
        for case_index, pair in enumerate(FIXED_CASES):
            try:
                compare(machine, table, pair, mutation)
            except CaseFailure:
                caught_at = case_index
                break
        if caught_at is None:
            print(f"mutant {mutation}: NOT CAUGHT")
            uncaught.append(mutation)
        else:
            print(f"mutant {mutation}: caught by fixed case {caught_at}")
    if uncaught:
        raise SystemExit(f"uncaught mutants: {uncaught}")
    print(f"{len(MUTATIONS)} mutants caught")


if __name__ == "__main__":
    main()