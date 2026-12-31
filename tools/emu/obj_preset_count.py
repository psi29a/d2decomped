# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00665860 (obj_preset_count) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python obj_preset_count.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_00665860

FUN_00665860 (0x00665860..0x006658d1, 114 bytes) counts an act's DS1 object
preset entries: one stack byte, the act (ret 4). It walks the act's row of
the u32 table[5][150] at 0x748ad8 (600 bytes per act) six entries at a time
and answers the index of the first 0, or 150 when the row has none. It is a
leaf and runs as is on the game.exe table.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
LIMIT = 4000
SEED = 679
NAME = "obj_preset_count"

FUNC = 0x00665860
TABLE = 0x00748AD8
ROW = 150
ACTS = 5


def setup(machine):
    pass


def run_case(machine, case):
    return machine.call(FUNC, case["act"], limit=LIMIT, require_return=True)


def row_of(machine, act, stride=ROW):
    base = TABLE + 4 * stride * act
    return [machine.r32(base + 4 * i) for i in range(ROW)]


def model(machine, case, stride=ROW, limit=ROW, stop_value=0):
    row = row_of(machine, case["act"] & 0xFF, stride)
    for i, value in enumerate(row[:limit]):
        if value == stop_value:
            return i
    return limit


MACHINE = None


def predict(case):
    return model(MACHINE, case)


def mutated_predict(name, case):
    if name == "stride_149":
        return model(MACHINE, case, stride=149)
    if name == "limit_144":
        return model(MACHINE, case, limit=144)
    if name == "act_plus_1":
        return model(MACHINE, dict(case, act=case["act"] + 1))
    if name == "count_nonzero_prefix_plus_one":
        value = model(MACHINE, case)
        return value + 1
    raise ValueError(name)


MUTATIONS = {
    "stride_149": "act rows 149 entries apart instead of 150",
    "limit_144": "scan stops after 144 entries",
    "act_plus_1": "next act's row counted",
    "count_nonzero_prefix_plus_one": "answer one past the first 0",
}

FIXED_CASES = [{"act": a} for a in range(ACTS)] + [{"act": 0x100}, {"act": 0x104}]


def make_case(rng):
    return {"act": rng.randrange(ACTS)}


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

    global MACHINE
    machine = emu.Emu(args.exe)
    MACHINE = machine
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
