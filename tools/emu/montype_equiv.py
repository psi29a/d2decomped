# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0057a830 (montype_equiv) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python montype_equiv.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_0057a830

FUN_0057a830 (0x0057a830..0x0057a874, 69 bytes) is fastcall: ECX monster
type A, EDX monster type B. The data block pointer is DAT_00744304; its
+0xc40 is the MonType count, +0xc44 the equivalence matrix and +0xc48 the
dwords per row. Unless A and B are both above 0 (signed) and below the
count, it returns 0. Otherwise it returns the dword of row B, column A / 32,
masked with bit A % 32 of the mask table at 0x006ce268.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x0057A830
DATA_PTR = 0x00744304
LIMIT = 2000
M32 = 0xFFFFFFFF


def signed(v):
    return v - (1 << 32) if v & 0x80000000 else v


def run_case(machine, case):
    rows = case["rows"]
    per_row = case["per_row"]
    block = machine.alloc(0xC50)
    matrix = machine.alloc(4 * per_row * len(rows) + 4)
    machine.w32(DATA_PTR, block)
    machine.w32(block + 0xC40, case["count"])
    machine.w32(block + 0xC44, matrix)
    machine.w32(block + 0xC48, per_row)
    for r, row in enumerate(rows):
        for c, v in enumerate(row):
            machine.w32(matrix + 4 * (r * per_row + c), v)
    return machine.call(FUNC, ecx=case["a"] & M32, edx=case["b"] & M32, limit=LIMIT, require_return=True)


def model(case, low_ok=False, high_inclusive=False, swap=False):
    a, b = case["a"], case["b"]
    if swap:
        a, b = b, a
    sa, sb, n = signed(a), signed(b), case["count"]
    if (sa < 0 if low_ok else sa <= 0) or (sa > n if high_inclusive else sa >= n):
        return 0
    if (sb < 0 if low_ok else sb <= 0) or (sb > n if high_inclusive else sb >= n):
        return 0
    word = case["rows"][b][a >> 5]
    return word & (1 << (a & 31))


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "zero_allowed":
        return model(case, low_ok=True)
    if name == "count_allowed":
        return model(case, high_inclusive=True)
    if name == "row_of_a":
        return model(case, swap=True)
    if name == "bit_inverted":
        return model(case) ^ (1 << (case["a"] & 31))
    raise ValueError(name)


MUTATIONS = {
    "zero_allowed": "type 0 accepted",
    "count_allowed": "type equal to the count accepted",
    "row_of_a": "row A and bit B used instead of row B and bit A",
    "bit_inverted": "the tested bit returned inverted",
}

Z = [0, 0]
FIXED_CASES = [
    {"a": 1, "b": 2, "count": 40, "per_row": 2, "rows": [Z, Z, [2, 0]] + [Z] * 38},
    {"a": 33, "b": 3, "count": 40, "per_row": 2, "rows": [Z, Z, Z, [0, 2]] + [Z] * 37},
    {"a": 0, "b": 2, "count": 40, "per_row": 2, "rows": [[1, 0]] * 41},
    {"a": 2, "b": 0, "count": 40, "per_row": 2, "rows": [[4, 0]] * 41},
    {"a": 40, "b": 2, "count": 40, "per_row": 2, "rows": [Z, Z, [0, 0x100]] + [Z] * 38},
    {"a": 2, "b": 40, "count": 40, "per_row": 2, "rows": [[4, 0]] * 41},
    {"a": M32, "b": 2, "count": 40, "per_row": 2, "rows": [[M32, M32]] * 41},
    {"a": 2, "b": 0x80000000, "count": 40, "per_row": 2, "rows": [[M32, M32]] * 41},
    {"a": 3, "b": 1, "count": 40, "per_row": 2, "rows": [Z, [8, 0], [2, 0]] + [Z] * 38},
    {"a": 39, "b": 39, "count": 40, "per_row": 2, "rows": [Z] * 39 + [[0, 0x80], Z]},
]


def make_case(rng):
    count = rng.randrange(4, 40)
    rows = [[rng.getrandbits(32), rng.getrandbits(32)] for _ in range(count + 1)]

    def pick():
        r = rng.randrange(10)
        if r == 0:
            return 0
        if r == 1:
            return count
        if r == 2:
            return rng.randrange(0x80000000, 1 << 32)
        return rng.randrange(1, count)

    return {"a": pick(), "b": pick(), "count": count, "per_row": 2, "rows": rows}


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", default=os.environ.get("D2_GAME_EXE", ""))
    ap.add_argument("--count", type=int, default=30)
    ap.add_argument("--seed", type=int, default=570)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()
    if not args.exe or not Path(args.exe).is_file():
        raise SystemExit("pass --exe /path/to/Game.exe")
    if sha256(args.exe) != GAME_SHA256:
        raise SystemExit("unexpected Game.exe sha256")

    rng = random.Random(args.seed)
    cases = list(FIXED_CASES)
    while len(cases) < args.count:
        cases.append(make_case(rng))

    machine = emu.Emu(args.exe)
    results = []
    fails = []
    for idx, case in enumerate(cases):
        actual = run_case(machine, case)
        results.append(actual)
        exp = predict(case)
        if actual != exp:
            fails.append(f"case {idx}: got {actual!r} != exp {exp!r}")

    if args.mutation_check and not fails:
        for mname, desc in MUTATIONS.items():
            if not any(mutated_predict(mname, c) != a for c, a in zip(cases, results, strict=True)):
                fails.append(f"mutant escaped: {mname} ({desc})")

    if fails:
        for line in fails:
            print("FAIL:", line)
        raise SystemExit(1)
    print(f"PASS: montype_equiv ({len(cases)} cases, {len(MUTATIONS)} mutants)")


if __name__ == "__main__":
    main()
