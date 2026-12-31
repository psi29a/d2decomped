# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_006632c0 (weapon_class_index) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python weapon_class_index.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_006632c0

FUN_006632c0 (0x006632c0..0x00663302, 67 bytes): EAX the unit. It calls
FUN_0064f380(unit, unit +0x60, &out, -1, 1) and looks the returned weapon
class up in the 14 pairs at 0x00748418. It compares the class with the
second dword of each pair and returns the first dword of the matching pair,
or -1 when none matches. FUN_0064f380 is stubbed.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x006632C0
GET_CLASS = 0x0064F380
LIMIT = 2000
M32 = 0xFFFFFFFF

PAIRS = [(0, 0), (1, 3), (2, 6), (3, 2), (4, 5), (5, 1), (6, 7),
         (7, 4), (8, 8), (9, 9), (10, 10), (11, 11), (12, 12), (13, 13)]
STATE = {}
CALLS = []


def on_class(e):
    out = e.arg(2)
    CALLS.append((e.arg(0), e.arg(1), e.arg(3), e.arg(4)))
    e.w32(out, STATE["cls"])
    return 0


def run_case(machine, case):
    CALLS.clear()
    STATE["cls"] = case["cls"]
    unit = machine.alloc(0x70)
    machine.w32(unit + 0x60, case["inv"])
    eax = machine.call(FUNC, regs={"eax": unit}, limit=LIMIT, require_return=True)
    return unit, eax, list(CALLS)


def lookup(cls, pairs=PAIRS, swap=False):
    for first, second in pairs:
        key, value = (first, second) if swap else (second, first)
        if cls == key:
            return value
    return -1


def model(case, unit, pairs=PAIRS, swap=False, miss=M32):
    calls = [(unit, case["inv"], M32, 1)]
    found = lookup(case["cls"], pairs, swap)
    return (miss if found == -1 else found), calls


def predict(case):
    unit, _, _ = case["_run"]
    return model(case, unit)


def mutated_predict(name, case):
    unit, _, _ = case["_run"]
    if name == "pair_swapped":
        return model(case, unit, swap=True)
    if name == "miss_zero":
        return model(case, unit, miss=0)
    if name == "thirteen_pairs":
        return model(case, unit, pairs=PAIRS[:13])
    if name == "identity":
        return case["cls"], [(unit, case["inv"], M32, 1)]
    raise ValueError(name)


MUTATIONS = {
    "pair_swapped": "the pair's first dword matched and the second returned",
    "miss_zero": "an unmatched class returns 0 instead of -1",
    "thirteen_pairs": "only 13 pairs searched",
    "identity": "the class returned unchanged",
}

FIXED_CASES = [
    {"cls": 0, "inv": 0x1000},
    {"cls": 3, "inv": 0x1000},
    {"cls": 6, "inv": 0x2000},
    {"cls": 1, "inv": 0x2000},
    {"cls": 13, "inv": 0x3000},
    {"cls": 14, "inv": 0x3000},
    {"cls": 2, "inv": 0x4000},
    {"cls": 7, "inv": 0x4000},
]


def make_case(rng):
    return {"cls": rng.choice([rng.randrange(0, 16), rng.randrange(1 << 32)]), "inv": rng.randrange(1 << 32)}


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", default=os.environ.get("D2_GAME_EXE", ""))
    ap.add_argument("--count", type=int, default=30)
    ap.add_argument("--seed", type=int, default=561)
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
    machine.hook(GET_CLASS, on_class, 5)
    results = []
    fails = []
    for idx, case in enumerate(cases):
        run = run_case(machine, case)
        case["_run"] = run
        actual = (run[1], run[2])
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
    print(f"PASS: weapon_class_index ({len(cases)} cases, {len(MUTATIONS)} mutants)")


if __name__ == "__main__":
    main()
