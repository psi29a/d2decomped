# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_006314a0 (calc_name_operand) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python calc_name_operand.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_006314a0

FUN_006314a0 (0x006314a0..0x0063152d, 142 bytes) classifies a calc name,
fastcall ECX name, EDX output, two stack words (ret 8). Unless the first
stack word is 1 and the second is 3, it answers 0 and leaves the output
alone. When the table [0x96c800] is non-null and FUN_006bd3c0(table, name,
0) is >= 0, it stores 1 in the output and answers that index. Otherwise it
compares the name (FUN_00413590, 0x20 bytes) with 0x6e63c4: equal stores 0
and answers 1. Else with 0x6e63c0: equal stores 0 and answers 2. Else it
compares with 0x6e63b8, stores 0 and answers 0. The callees are stubbed
and recorded.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
LIMIT = 4000
SEED = 727
NAME = "calc_name_operand"

FUNC = 0x006314A0
LOOKUP = 0x006BD3C0
COMPARE = 0x00413590
TABLE = 0x0096C800


class Rig:
    def __init__(self, machine):
        self.machine = machine
        self.case = None
        self.calls = []
        self.name = machine.alloc(0x40)
        self.out = machine.alloc(4)
        self.table = machine.alloc(0x20)
        machine.hook(LOOKUP, self._lookup, 3)
        machine.hook(COMPARE, self._compare, 3)

    def reset(self, case):
        self.case = case
        self.calls = []

    def _lookup(self, e):
        self.calls.append(("lookup", e.arg(0) == self.table, e.arg(1) == self.name, e.arg(2)))
        return self.case["found"] & 0xFFFFFFFF

    def _compare(self, e):
        self.calls.append(("cmp", e.arg(0) == self.name, e.arg(1), e.arg(2)))
        return 0 if self.case["match"] == e.arg(1) else 1


RIG = None


def setup(machine):
    global RIG
    RIG = Rig(machine)


def run_case(machine, case):
    rig = RIG
    rig.reset(case)
    m = machine
    m.w32(TABLE, self_table(rig, case))
    m.w32(rig.out, 0xEEEEEEEE)
    answer = m.call(FUNC, case["a0"], case["a1"], ecx=rig.name, edx=rig.out, limit=LIMIT, require_return=True)
    return answer, m.r32(rig.out), list(rig.calls)


def self_table(rig, case):
    return rig.table if case["table"] else 0


def model(case, second=3, accr=0x6E63C4, mod=0x6E63C0):
    calls = []
    if case["a0"] != 1 or case["a1"] != second:
        return 0, 0xEEEEEEEE, calls
    if case["table"]:
        calls.append(("lookup", True, True, 0))
        found = case["found"]
        if found >= 0x80000000:
            found -= 1 << 32
        if found >= 0:
            return found, 1, calls
    calls.append(("cmp", True, accr, 0x20))
    if case["match"] == accr:
        return 1, 0, calls
    calls.append(("cmp", True, mod, 0x20))
    if case["match"] == mod:
        return 2, 0, calls
    calls.append(("cmp", True, 0x6E63B8, 0x20))
    return 0, 0, calls


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "second_is_2":
        return model(case, second=2)
    if name == "accr_mod_swapped":
        return model(case, accr=0x6E63C0, mod=0x6E63C4)
    if name == "lookup_ignored":
        return model(dict(case, table=False))
    if name == "outside_clears_output":
        answer, out, calls = model(case)
        if case["a0"] != 1 or case["a1"] != 3:
            out = 0
        return answer, out, calls
    raise ValueError(name)


MUTATIONS = {
    "second_is_2": "second stack word 2 accepted instead of 3",
    "accr_mod_swapped": "accr and mod answers swapped",
    "lookup_ignored": "stat table lookup skipped",
    "outside_clears_output": "output cleared outside stat",
}

BASE = {"a0": 1, "a1": 3, "table": True, "found": -1, "match": 0}

FIXED_CASES = [
    dict(BASE, found=4),
    dict(BASE, found=0),
    dict(BASE),
    dict(BASE, match=0x6E63C4),
    dict(BASE, match=0x6E63C0),
    dict(BASE, match=0x6E63B8),
    dict(BASE, table=False, match=0x6E63C4),
    dict(BASE, a0=2, found=4),
    dict(BASE, a1=2, found=4),
    dict(BASE, a1=4),
]


def make_case(rng):
    return {"a0": rng.choice([1, 1, 1, 0, 2]), "a1": rng.choice([3, 3, 3, 2, 4]), "table": rng.random() < 0.7,
            "found": rng.choice([-1, -5, 0, 3, 9]), "match": rng.choice([0, 0x6E63C4, 0x6E63C0, 0x6E63B8])}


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
