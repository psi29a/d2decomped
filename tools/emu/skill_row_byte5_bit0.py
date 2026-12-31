# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00462560 (skill_row_byte5_bit0) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python skill_row_byte5_bit0.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_00462560

FUN_00462560 (0x00462560..0x004625a9, 74 bytes) takes a skill node in EAX and
returns 0 or 1. A null node answers 0. Otherwise skill_node_id
FUN_00643ce0(node, ".\\UNIT\\Player.cpp", 0x75a) gives the skill id; an id
below 0 or at least the Skills row count at [DAT_00744304 + 0xba0] selects a
null row, and the null row's read of address 5 is left out of this oracle.
A valid id selects the row [DAT_00744304 + 0xb98] + id * 0x23c, and the
answer is 1 when byte +5 of the row has the bit of the mask byte at
0x6ce268 set.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
LIMIT = 2000
SEED = 581
NAME = "skill_row_byte5_bit0"

FUNC = 0x00462560
TABLES = 0x00744304
MASK = 0x006CE268
ROWS = 6
STRIDE = 0x23C

STATE = {}


def setup(machine):
    tables = machine.r32(TABLES)
    if tables == 0:
        tables = machine.alloc(0xC00)
        machine.w32(TABLES, tables)
    rows = machine.alloc(ROWS * STRIDE)
    machine.w32(tables + 0xB98, rows)
    machine.w32(tables + 0xBA0, ROWS)
    STATE["rows"] = rows


def run_case(machine, case):
    rows = STATE["rows"]
    for i, b in enumerate(case["bytes"]):
        machine.mu.mem_write(rows + i * STRIDE + 5, bytes([b]))
    node = 0
    if not case["null_node"]:
        node = machine.alloc(0x10)
        rec = machine.alloc(0x10)
        machine.mu.mem_write(rec, (case["skill"] & 0xFFFF).to_bytes(2, "little"))
        machine.w32(node, rec)
    return machine.call(FUNC, regs={"eax": node}, limit=LIMIT, require_return=True)


def model(case, mask=1, off_shift=0, null_is_one=False):
    if case["null_node"]:
        return 1 if null_is_one else 0
    sid = case["skill"] & 0xFFFF
    if sid >= 0x8000:
        sid -= 0x10000
    if sid < 0 or sid >= ROWS:
        raise ValueError("null row reads address 5")
    return 1 if case["bytes"][sid] & (mask << off_shift) else 0


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "mask_2":
        return model(case, mask=2)
    if name == "null_one":
        return model(case, null_is_one=True)
    if name == "next_row":
        c = dict(case)
        sid = (case["skill"] + 1) % ROWS
        c["skill"] = sid
        return model(c)
    raise ValueError(name)


MUTATIONS = {
    "mask_2": "bit 1 of row byte +5 tested instead of bit 0",
    "null_one": "null node answers 1",
    "next_row": "row of the next skill id read",
}

FIXED_CASES = [
    {"null_node": True, "skill": 0, "bytes": [1, 1, 1, 1, 1, 1]},
    {"null_node": False, "skill": 0, "bytes": [1, 0, 0, 0, 0, 0]},
    {"null_node": False, "skill": 3, "bytes": [1, 1, 1, 0, 1, 1]},
    {"null_node": False, "skill": 5, "bytes": [0, 0, 0, 0, 0, 3]},
    {"null_node": False, "skill": 2, "bytes": [0, 0, 2, 0, 0, 0]},
    {"null_node": False, "skill": 1, "bytes": [0, 0xFE, 0, 0, 0, 0]},
]


def make_case(rng):
    return {"null_node": rng.random() < 0.2, "skill": rng.randrange(0, ROWS),
            "bytes": [rng.randrange(0, 256) for _ in range(ROWS)]}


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
