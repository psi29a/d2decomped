# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00573040 (monster_switch_ai) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python monster_switch_ai.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_00573040

FUN_00573040 (0x00573040..0x0057308e, 79 bytes) takes a unit in EAX and
returns 1 or 0. It answers 0 for a null unit, a unit whose type dword is not
1, or a class at +4 that is negative or at least the MonStats row count at
[DAT_00744304 + 0xa80]. Otherwise the row is [DAT_00744304 + 0xa78] +
class * 0x1a8, and the answer is 1 when byte +0xe of the row has a bit of
the mask at 0x6ce268 set.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
LIMIT = 2000
SEED = 591
NAME = "monster_switch_ai"

FUNC = 0x00573040
TABLES = 0x00744304
ROWS = 5
STRIDE = 0x1A8
STATE = {}


def setup(machine):
    tables = machine.r32(TABLES)
    if tables == 0:
        tables = machine.alloc(0xC00)
        machine.w32(TABLES, tables)
    rows = machine.alloc(ROWS * STRIDE)
    machine.w32(tables + 0xA78, rows)
    machine.w32(tables + 0xA80, ROWS)
    STATE["rows"] = rows


def run_case(machine, case):
    rows = STATE["rows"]
    for i, b in enumerate(case["bytes"]):
        machine.mu.mem_write(rows + i * STRIDE + 0x0E, bytes([b]))
    unit = 0
    if not case["null_unit"]:
        unit = machine.alloc(0x10)
        machine.w32(unit, case["type"])
        machine.w32(unit + 4, case["cls"] & 0xFFFFFFFF)
    return machine.call(FUNC, regs={"eax": unit}, limit=LIMIT, require_return=True)


def model(case, mask=1, monster_type=1):
    if case["null_unit"] or case["type"] != monster_type:
        return 0
    cls = case["cls"]
    if cls < 0 or cls >= ROWS:
        return 0
    return 1 if case["bytes"][cls] & mask else 0


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "mask_2":
        return model(case, mask=2)
    if name == "type_0":
        return model(case, monster_type=0)
    if name == "ignore_range":
        c = dict(case)
        if c["cls"] < 0 or c["cls"] >= ROWS:
            c["cls"] = 0
        return model(c)
    raise ValueError(name)


MUTATIONS = {
    "mask_2": "bit 1 of row byte +0xe tested instead of bit 0",
    "type_0": "unit type 0 accepted instead of 1",
    "ignore_range": "class range not checked",
}

FIXED_CASES = [
    {"null_unit": True, "type": 1, "cls": 0, "bytes": [1, 1, 1, 1, 1]},
    {"null_unit": False, "type": 0, "cls": 0, "bytes": [1, 1, 1, 1, 1]},
    {"null_unit": False, "type": 1, "cls": 0, "bytes": [1, 0, 0, 0, 0]},
    {"null_unit": False, "type": 1, "cls": 2, "bytes": [0, 0, 2, 0, 0]},
    {"null_unit": False, "type": 1, "cls": -1, "bytes": [1, 1, 1, 1, 1]},
    {"null_unit": False, "type": 1, "cls": 5, "bytes": [1, 1, 1, 1, 1]},
    {"null_unit": False, "type": 1, "cls": 4, "bytes": [0, 0, 0, 0, 0xFF]},
    {"null_unit": False, "type": 2, "cls": 1, "bytes": [1, 1, 1, 1, 1]},
]


def make_case(rng):
    return {"null_unit": rng.random() < 0.15, "type": rng.choice([0, 1, 1, 1, 2]),
            "cls": rng.choice([-1, 0, 1, 2, 3, 4, 5, 6]), "bytes": [rng.randrange(0, 256) for _ in range(ROWS)]}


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
