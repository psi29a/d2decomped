# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00620e40 (charstats_velocity) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python charstats_velocity.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_00620e40

FUN_00620e40 (0x00620e40..0x00620e7b, 62 bytes) is stdcall with four stack
arguments (ret 0x10): an unused first argument, a CharStats class index, and
two output pointers. When the index is >= 0 and below the CharStats row count
at [DAT_00744304 + 0xbc8], the row is [DAT_00744304 + 0xbc4] + index * 0xc4;
otherwise the row pointer is 0 (and the reads below hit address 0x40). It
stores the row's WalkVelocity byte at +0x40 as a dword through the first
output and RunVelocity at +0x41 through the second.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
LIMIT = 2000

FUNC = 0x00620E40
TABLES = 0x00744304
SENT = 0xEEEEEEEE


def run_case(machine, case):
    tables = machine.r32(TABLES)
    if tables == 0:
        tables = machine.alloc(0xC00)
        machine.w32(TABLES, tables)
    if machine.r32(tables + 0xBC8) == 0:
        rows = machine.alloc(7 * 0xC4)
        for i in range(7):
            machine.mu.mem_write(rows + i * 0xC4 + 0x40, bytes([6 + i, 9 + 2 * i]))
        machine.w32(tables + 0xBC4, rows)
        machine.w32(tables + 0xBC8, 7)
    count = machine.r32(tables + 0xBC8)
    out1 = machine.alloc(4)
    out2 = machine.alloc(4)
    machine.w32(out1, SENT)
    machine.w32(out2, SENT)
    idx = case["index"]
    if idx < 0 or idx >= count:
        return "skipped"
    machine.call(FUNC, 0, idx, out1, out2, limit=LIMIT, require_return=True)
    base = machine.r32(tables + 0xBC4)
    row = base + idx * 0xC4
    seen = (machine.r32(out1), machine.r32(out2), machine.read(row + 0x40, 1)[0], machine.read(row + 0x41, 1)[0], count)
    case["seen"] = seen
    return seen


def model(case, swap=False, off=0):
    a, b, walk, run, count = case["seen"]
    if swap:
        walk, run = run, walk
    return walk, run, walk if not swap else run, run if not swap else walk, count


def predict(case):
    a, b, walk, run, count = case["seen"]
    return walk, run, walk, run, count


def mutated_predict(name, case):
    a, b, walk, run, count = case["seen"]
    if name == "swapped":
        return run, walk, walk, run, count
    if name == "walk_twice":
        return walk, walk, walk, run, count
    if name == "run_twice":
        return run, run, walk, run, count
    raise ValueError(name)


MUTATIONS = {
    "swapped": "walk and run velocities swapped",
    "walk_twice": "both outputs get WalkVelocity",
    "run_twice": "both outputs get RunVelocity",
}

FIXED_CASES = [{"index": i} for i in (0, 1, 2, 3, 4, 5, 6)]


def make_case(rng):
    return {"index": rng.randrange(0, 7)}

def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", default=os.environ.get("D2_GAME_EXE", ""))
    ap.add_argument("--count", type=int, default=30)
    ap.add_argument("--seed", type=int, default=551)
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
    print(f"PASS: charstats_velocity ({len(cases)} cases, {len(MUTATIONS)} mutants)")


if __name__ == "__main__":
    main()
