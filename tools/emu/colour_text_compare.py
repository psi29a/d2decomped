# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00526610 (colour_text_compare) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python colour_text_compare.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_00526610

FUN_00526610 (0x00526610..0x005266b7, 168 bytes) compares two UTF-16
strings case-insensitively, ECX the first string, EDX the second, one
stack word a count (ret 4). A unit below 0x100 is folded through the word
table at 0x730578, which maps a-z to A-Z; other units are kept. While the
first string has not ended, it walks: it stops when the second string
ends, when the count of pairs is used up (the count is checked before
each pair), or when the folded units differ. After an equal pair it
reloads that same pair and advances both pointers, so when the walk then
stops because the second string ended, the count ran out, or the first
string ended, the answer compares the last equal pair and is 0. It
answers -1 when the folded second unit still held is above the folded
first unit, 1 when it is below, and 0 when equal. No
callee.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
LIMIT = 8000
SEED = 775
NAME = "colour_text_compare"

FUNC = 0x00526610
FOLD = 0x00730578


class Rig:
    def __init__(self, machine):
        self.machine = machine
        self.left = machine.alloc(0x40)
        self.right = machine.alloc(0x40)
        self.fold = [int.from_bytes(machine.read(FOLD + 2 * i, 2), "little") for i in range(0x100)]

    def reset(self, case):
        self.case = case


RIG = None


def setup(machine):
    global RIG
    RIG = Rig(machine)


def put(machine, addr, units):
    data = b"".join((u & 0xFFFF).to_bytes(2, "little") for u in units) + b"\0\0"
    machine.mu.mem_write(addr, data)


def run_case(machine, case):
    rig = RIG
    rig.reset(case)
    snap = {"a": list(case["a"]), "b": list(case["b"]), "count": case["count"]}
    put(machine, rig.left, snap["a"])
    put(machine, rig.right, snap["b"])
    answer = machine.call(FUNC, snap["count"] & 0xFFFFFFFF, ecx=rig.left, edx=rig.right,
                          limit=LIMIT, require_return=True)
    return answer - (1 << 32) if answer >= 1 << 31 else answer


def fold(rig, u):
    u &= 0xFFFF
    return rig.fold[u] if u < 0x100 else u


def model(case, count_shift=0, fold_case=True):
    rig = RIG
    left = list(case["a"]) + [0]
    right = list(case["b"]) + [0]

    def f(u):
        return fold(rig, u) if fold_case else (u & 0xFFFF)

    i = 0
    fu = f(left[0])
    fv = f(right[0])
    if left[0] != 0:
        n = (case["count"] + count_shift) & 0xFFFFFFFF
        while True:
            if right[i] == 0:
                break
            if n == 0:
                break
            n = (n - 1) & 0xFFFFFFFF
            if fu != fv:
                break
            # The reload reads the pair just compared, then both pointers advance.
            fu = f(left[i])
            fv = f(right[i])
            i += 1
            if left[i] == 0:
                break
    if fv > fu:
        return -1
    return 1 if fv < fu else 0


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "count_plus_one":
        return model(case, count_shift=1)
    if name == "no_fold":
        return model(case, fold_case=False)
    if name == "sign_flipped":
        return -model(case)
    if name == "always_equal":
        return 0
    raise ValueError(name)


MUTATIONS = {
    "count_plus_one": "one extra pair allowed before the count stops the walk",
    "no_fold": "letters compared without case folding",
    "sign_flipped": "comparison result sign flipped",
    "always_equal": "always answers 0",
}


def case(a, b, count):
    return {"a": a, "b": b, "count": count}


FIXED_CASES = [
    case([0x41], [0x41], 5),
    case([0x61], [0x41], 5),
    case([0x41, 0x42], [0x41, 0x43], 5),
    case([0x41, 0x43], [0x41, 0x42], 5),
    case([0x41, 0x62], [0x61, 0x42], 1),
    case([0x41, 0x62, 0x43], [0x61, 0x42, 0x44], 1),
    case([0x41], [0x41, 0x42], 0),
    case([], [0x41], 3),
    case([0x41], [], 3),
    case([0x150], [0x150], 2),
    case([0x7A], [0x79], 0),
    case([0x41, 0x43], [0x41, 0x42], 1),
    case([0x41, 0x42, 0x45], [0x41, 0x42, 0x44], 2),
]


def make_case(rng):
    alpha = [0x41, 0x61, 0x42, 0x62, 0x43, 0x30, 0x150, 0xE9]

    def s():
        return [rng.choice(alpha) for _ in range(rng.randrange(0, 5))]
    return {"a": s(), "b": s(), "count": rng.choice([0, 1, 2, 3, 8])}


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", default=os.environ.get("D2_GAME_EXE", ""))
    ap.add_argument("--count", type=int, default=30)
    ap.add_argument("--seed", type=int, default=SEED)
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
    setup(machine)
    results = []
    fails = []
    for idx, case in enumerate(cases):
        try:
            actual = run_case(machine, case)
        except RuntimeError as err:
            fails.append(f"case {idx}: {err}")
            results.append(None)
            continue
        results.append(actual)
        exp = predict(case)
        if actual != exp:
            fails.append(f"case {idx}: got {actual!r} != exp {exp!r}")

    if args.mutation_check and not fails:
        for mname, desc in MUTATIONS.items():
            if not any(mutated_predict(mname, case) != actual
                       for case, actual in zip(cases, results, strict=True)):
                fails.append(f"mutant escaped: {mname} ({desc})")

    if fails:
        for line in fails:
            print("FAIL:", line)
        raise SystemExit(1)
    print(f"PASS: {NAME} ({len(cases)} cases, {len(MUTATIONS)} mutants)")


if __name__ == "__main__":
    main()
