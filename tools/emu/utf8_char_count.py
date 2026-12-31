# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_005262a0 (utf8_char_count) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python utf8_char_count.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_005262a0

FUN_005262a0 (0x005262a0..0x005262ee, 79 bytes) is fastcall with the text in
ECX and a signed byte budget in EDX, and returns a character count. While the
budget is positive and the current byte is not NUL, utf8_char_len
FUN_00526200(text, budget) gives the sequence length. A length of -1 skips
one byte and spends one budget byte without counting. Otherwise the sequence
bytes are stepped over; if a NUL appears inside it the count stops there,
else the count grows by 1 and the budget shrinks by the length.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
LIMIT = 20000
SEED = 590
NAME = "utf8_char_count"

FUNC = 0x005262A0


def setup(machine):
    pass


def run_case(machine, case):
    data = bytes(case["data"]) + b"\0"
    p = machine.alloc(len(data) + 1)
    machine.mu.mem_write(p, data)
    return machine.call(FUNC, ecx=p, edx=case["budget"] & 0xFFFFFFFF, limit=LIMIT, require_return=True)


def seq_len(data, i, budget):
    b = data[i]
    if b < 0x80:
        n = 1
    elif b >= 0xC2 and b <= 0xDF:
        n = 2
    elif b >= 0xE0 and b <= 0xEF:
        n = 3
    elif b >= 0xF0 and b <= 0xF4:
        n = 4
    else:
        return -1
    if n > budget:
        return -1
    for k in range(1, n):
        c = data[i + k]
        if c == 0 or (c & 0xC0) != 0x80:
            return -1
    if n == 3:
        if b == 0xE0 and data[i + 1] < 0xA0:
            return -1
        if b == 0xED and data[i + 1] >= 0xA0:
            return -1
    if n == 4:
        if b == 0xF0 and data[i + 1] < 0x90:
            return -1
        if b == 0xF4 and data[i + 1] >= 0x90:
            return -1
    return n


def model(case, count_invalid=False, count_truncated=True):
    data = bytes(case["data"]) + b"\0"
    budget = case["budget"]
    if budget >= 0x80000000:
        budget -= 0x100000000
    i = 0
    count = 0
    while budget > 0 and data[i] != 0:
        n = seq_len(data, i, budget)
        if n == -1:
            if count_invalid:
                count += 1
            i += 1
            budget -= 1
            continue
        stopped = False
        for _ in range(n):
            if data[i] == 0:
                stopped = True
                break
            i += 1
        if stopped:
            if count_truncated:
                pass
            return count
        count += 1
        budget -= n
    return count


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "count_invalid":
        return model(case, count_invalid=True)
    if name == "budget_bytes":
        return len([b for b in bytes(case["data"])[:max(case["budget"], 0)] if b])
    if name == "ascii_only":
        data = bytes(case["data"])
        budget = case["budget"] if case["budget"] < 0x80000000 else 0
        n = 0
        for b in data[:budget]:
            if b == 0:
                break
            n += 1
        return n
    raise ValueError(name)


MUTATIONS = {
    "count_invalid": "invalid byte counted as a character",
    "budget_bytes": "budget counted in bytes regardless of sequences",
    "ascii_only": "continuation bytes counted as characters",
}

FIXED_CASES = [
    {"data": [0x41, 0x42, 0x43], "budget": 3},
    {"data": [0x41, 0x42, 0x43], "budget": 2},
    {"data": [0x41, 0x42, 0x43], "budget": 0},
    {"data": [0x41, 0x42, 0x43], "budget": 0xFFFFFFFF},
    {"data": [0xC3, 0xA9, 0x41], "budget": 3},
    {"data": [0xC3, 0xA9, 0x41], "budget": 1},
    {"data": [0xE2, 0x82, 0xAC, 0x42], "budget": 4},
    {"data": [0xFF, 0x41], "budget": 2},
    {"data": [0xC3, 0x28], "budget": 2},
    {"data": [], "budget": 5},
    {"data": [0xF0, 0x9F, 0x98, 0x80], "budget": 4},
    {"data": [0xC3], "budget": 5},
]


def make_case(rng):
    pool = [0x41, 0x62, 0xC3, 0xA9, 0xE2, 0x82, 0xAC, 0xF0, 0x9F, 0x98, 0x80, 0xFF, 0x80, 0xC0, 0xED]
    n = rng.randrange(0, 9)
    return {"data": [rng.choice(pool) for _ in range(n)], "budget": rng.choice([rng.randrange(0, 10), 0xFFFFFFFF, 0xFFFFFFFE])}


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
            if not any(mutated_predict(mname, c) != a for c, a in zip(cases, results, strict=True)):
                fails.append(f"mutant escaped: {mname} ({desc})")

    if fails:
        for line in fails:
            print("FAIL:", line)
        raise SystemExit(1)
    print(f"PASS: {NAME} ({len(cases)} cases, {len(MUTATIONS)} mutants)")


if __name__ == "__main__":
    main()
