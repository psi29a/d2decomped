# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00452180 (wide_upper) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python wide_upper.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_00452180

FUN_00452180 (0x00452180..0x004521b4, 53 bytes) upper-cases a UTF-16 string
in place, the string in ECX, and returns nothing meaningful. A null string
does nothing. Otherwise it asks wide_length (FUN_00526800) for the length and
replaces each unit below 0x100 by the word at 0x730578 + 2 * unit (the
Latin-1 upper-case table); units of 0x100 and above are left unchanged.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
LIMIT = 4000


FUNC = 0x00452180
TABLE = 0x00730578


def run_case(machine, case):
    TABLE_CACHE["t"] = [machine.r16(TABLE + 2 * i) for i in range(256)]
    if case["null"]:
        machine.call(FUNC, ecx=0, limit=LIMIT, require_return=True)
        return None
    units = list(case["units"])
    buf = machine.alloc(2 * len(units) + 2)
    for i, u in enumerate(units + [0]):
        machine.mu.mem_write(buf + 2 * i, (u & 0xFFFF).to_bytes(2, "little"))
    machine.call(FUNC, ecx=buf, limit=LIMIT, require_return=True)
    return [machine.r16(buf + 2 * i) for i in range(len(units) + 1)]


def model(machine_table, case, limit=0x100, table=True):
    if case["null"]:
        return None
    out = []
    for u in case["units"]:
        if table and u < limit:
            out.append(machine_table[u])
        else:
            out.append(u)
    return out + [0]


TABLE_CACHE = {}


def table_of(case):
    return TABLE_CACHE["t"]


def predict(case):
    return model(TABLE_CACHE["t"], case)


def mutated_predict(name, case):
    t = TABLE_CACHE["t"]
    if name == "limit_80":
        return model(t, case, limit=0x80)
    if name == "no_table":
        return model(t, case, table=False)
    if name == "ascii_only":
        if case["null"]:
            return None
        out = [u - 0x20 if 0x61 <= u <= 0x7A else u for u in case["units"]]
        return out + [0]
    if name == "drop_last":
        full = model(t, case)
        if full is None or len(case["units"]) == 0:
            return full
        idx = len(case["units"]) - 1
        full[idx] = case["units"][idx]
        return full
    raise ValueError(name)


MUTATIONS = {
    "limit_80": "only units below 0x80 mapped",
    "no_table": "string left unchanged",
    "ascii_only": "only a-z upper-cased",
    "drop_last": "last unit not mapped",
}

FIXED_CASES = [
    {"null": True, "units": []},
    {"null": False, "units": []},
    {"null": False, "units": [ord(c) for c in "skill"]},
    {"null": False, "units": [0xE9, 0xFF, 0xF7, 0x9A, 0x100, 0x161, 0x41]},
    {"null": False, "units": [0x7A, 0x20, 0x61, 0xE0]},
]


def make_case(rng):
    n = rng.randrange(0, 9)
    pool = list(range(0x20, 0x100)) + [0x100, 0x161, 0x3B1, 0xFFFF]
    return {"null": rng.random() < 0.1, "units": [rng.choice(pool) for _ in range(n)]}

def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", default=os.environ.get("D2_GAME_EXE", ""))
    ap.add_argument("--count", type=int, default=30)
    ap.add_argument("--seed", type=int, default=541)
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
    print(f"PASS: wide_upper ({len(cases)} cases, {len(MUTATIONS)} mutants)")


if __name__ == "__main__":
    main()
