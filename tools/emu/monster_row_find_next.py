# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00656580 (monster_row_find_next) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python monster_row_find_next.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_00656580

FUN_00656580 (0x00656580..0x0065661b, 158 bytes) finds the next monster
table row matching a key. Four stack words (ret 0x10): a flag, two ids,
and a row pointer or null. The flag selects the word key at row +0: 0x64
when the flag is nonzero, else 0. Both ids are compared after adding 1.
The table base is the pointer at 0x96bdd0 and the row count the dword at
0x96bdd4; rows are 0x118 bytes. A null row pointer starts the scan at row
0 and ignores the dword at row +0x1c. A non-null row pointer starts the
scan at the row after that pointer, and a row matches its dword +0x1c
only when that dword equals the start row's +0x1c or the start row's
+0x1c is 0. A match needs word +0 equal to the key, dword +0xc equal to
the first id plus 1, and dword +0x10 equal to the second id plus 1. It
returns the matching row pointer, or 0 when none matches. No callee.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
LIMIT = 20000
SEED = 760
NAME = "monster_row_find_next"

FUNC = 0x00656580
TABLE_PTR = 0x0096BDD0
TABLE_COUNT = 0x0096BDD4
STRIDE = 0x118
ROWS = 6


class Rig:
    def __init__(self, machine):
        self.machine = machine
        self.table = machine.alloc(STRIDE * ROWS)
        machine.mu.mem_write(TABLE_PTR, self.table.to_bytes(4, "little"))
        machine.mu.mem_write(TABLE_COUNT, ROWS.to_bytes(4, "little"))

    def row(self, i):
        return self.table + STRIDE * i


RIG = None


def setup(machine):
    global RIG
    RIG = Rig(machine)


def put32(machine, addr, value):
    machine.mu.mem_write(addr, (value & 0xFFFFFFFF).to_bytes(4, "little"))


def label(ptr):
    if ptr == 0:
        return "null"
    off = ptr - RIG.table
    if 0 <= off < STRIDE * ROWS and off % STRIDE == 0:
        return f"row{off // STRIDE}"
    return f"other:{ptr:#x}"


def run_case(machine, case):
    rig = RIG
    snap = {
        "flag": case["flag"],
        "id1": case["id1"],
        "id2": case["id2"],
        "start": case["start"],
        "rows": [dict(r) for r in case["rows"]],
    }
    for i, row in enumerate(snap["rows"]):
        base = rig.row(i)
        machine.mu.mem_write(base, (row["key"] & 0xFFFF).to_bytes(2, "little"))
        put32(machine, base + 0xC, row["a"])
        put32(machine, base + 0x10, row["b"])
        put32(machine, base + 0x1C, row["tag"])
    start = 0 if snap["start"] is None else rig.row(snap["start"])
    answer = machine.call(FUNC, snap["flag"], snap["id1"], snap["id2"], start,
                          limit=LIMIT, require_return=True)
    return label(answer)


def model(case, id_bias=1, key_on=0x64, skip_tag=False, start_same=False):
    rows = case["rows"]
    key = key_on if case["flag"] else (0 if key_on == 0x64 else 0x64)
    if case["start"] is None:
        begin = 0
        tag = 0
        use_tag = False
    else:
        begin = case["start"] if start_same else case["start"] + 1
        tag = rows[case["start"]]["tag"]
        use_tag = tag != 0 and not skip_tag
    for i in range(begin, len(rows)):
        row = rows[i]
        if row["a"] != ((case["id1"] + id_bias) & 0xFFFFFFFF):
            continue
        if row["b"] != ((case["id2"] + id_bias) & 0xFFFFFFFF):
            continue
        if row["key"] != key:
            continue
        if use_tag and row["tag"] != tag:
            continue
        return f"row{i}"
    return "null"


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "ids_unbiased":
        return model(case, id_bias=0)
    if name == "key_inverted":
        return model(case, key_on=0)
    if name == "tag_ignored":
        return model(case, skip_tag=True)
    if name == "start_inclusive":
        return model(case, start_same=True)
    raise ValueError(name)


MUTATIONS = {
    "ids_unbiased": "ids compared without adding 1",
    "key_inverted": "flag selects key 0 instead of 0x64",
    "tag_ignored": "dword +0x1c never required to match",
    "start_inclusive": "scan starts at the given row instead of the next",
}


def row(key, a, b, tag):
    return {"key": key, "a": a, "b": b, "tag": tag}


def case(flag, id1, id2, start, rows):
    return {"flag": flag, "id1": id1, "id2": id2, "start": start, "rows": rows}


BASE = [
    row(0, 5, 7, 0),
    row(0x64, 5, 7, 0),
    row(0, 5, 7, 9),
    row(0, 5, 7, 3),
    row(0, 6, 7, 0),
    row(0, 5, 8, 0),
]

FIXED_CASES = [
    case(0, 4, 6, None, BASE),
    case(1, 4, 6, None, BASE),
    case(0, 4, 6, 0, BASE),
    case(0, 4, 6, 2, BASE),
    case(0, 4, 6, 1, [row(0, 5, 7, 0), row(0, 5, 7, 4), row(0, 5, 7, 4), row(0, 1, 1, 0), row(0, 1, 1, 0), row(0, 1, 1, 0)]),
    case(0, 4, 6, 5, BASE),
    case(0, 5, 6, None, BASE),
    case(0, 4, 7, None, BASE),
    case(2, 4, 6, None, BASE),
    case(0, 4, 6, 0, [row(0, 5, 7, 0)] * 6),
]


def make_case(rng):
    rows = [row(rng.choice([0, 0x64, 1]), rng.choice([4, 5, 6]), rng.choice([6, 7, 8]), rng.choice([0, 3, 4, 9]))
            for _ in range(ROWS)]
    start = rng.choice([None, 0, 1, 2, 3, 5])
    return case(rng.choice([0, 1, 2]), rng.choice([3, 4, 5]), rng.choice([5, 6, 7]), start, rows)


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
