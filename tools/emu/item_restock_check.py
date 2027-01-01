# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0062e5d0 (item_restock_check) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python item_restock_check.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_0062e5d0

FUN_0062e5d0 (0x0062e5d0..0x0062e653, 132 bytes) takes the unit in ESI
and no stack word (plain RET). A unit of type 4 gives its item class
FUN_00628700(+4); any other type gives class 0. It answers 0 when the
class is negative, not below the table count ([DAT_00744304] +0xbfc), the
row (0xe4 bytes, table +0xbf8) is null, or the row's byte +8 is 0. It
answers 0 when FUN_0062ba80(unit) or FUN_006289f0(unit) answers 0, or
FUN_0062a8d0(unit) answers non-zero. Otherwise it answers 1.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
LIMIT = 20000
SEED = 708
NAME = "item_restock_check"

FUNC = 0x0062E5D0
ITEM_CLASS = 0x00628700
CHECK_A = 0x0062BA80
CHECK_B = 0x006289F0
CHECK_C = 0x0062A8D0
TABLES = 0x00744304
ROW = 0xE4


class Rig:
    def __init__(self, machine):
        self.machine = machine
        self.case = None
        self.calls = []
        self.unit = machine.alloc(0x40)
        self.tables = machine.alloc(0xC00)
        self.rows = machine.alloc(ROW * 8)
        machine.hook(ITEM_CLASS, self._cls, 1)
        machine.hook(CHECK_A, self._a, 1)
        machine.hook(CHECK_B, self._b, 1)
        machine.hook(CHECK_C, self._c, 1)

    def _cls(self, engine):
        self.calls.append(("class", engine.arg(0)))
        return self.case["cls"] & 0xFFFFFFFF

    def _check(self, tag, engine):
        self.calls.append((tag, engine.arg(0) == self.unit))
        return self.case[tag]

    def _a(self, engine):
        return self._check("a", engine)

    def _b(self, engine):
        return self._check("b", engine)

    def _c(self, engine):
        return self._check("c", engine)


RIG = None


def setup(machine):
    global RIG
    RIG = Rig(machine)


def run_case(machine, case):
    rig = RIG
    rig.case = case
    rig.calls = []
    machine.w32(rig.unit, case["type"])
    machine.w32(rig.unit + 4, case["code"])
    machine.w32(TABLES, rig.tables)
    machine.w32(rig.tables + 0xBFC, case["count"])
    machine.w32(rig.tables + 0xBF8, 0 if case["null_rows"] else rig.rows)
    for i in range(8):
        machine.mu.mem_write(rig.rows + ROW * i + 8, bytes([1]))
    machine.mu.mem_write(rig.rows + ROW * case["row"] + 8, bytes([case["flag"]]))
    answer = machine.call(FUNC, limit=LIMIT, require_return=True, regs={"esi": rig.unit})
    return answer, rig.calls


def signed32(value):
    value &= 0xFFFFFFFF
    return value - 0x100000000 if value >= 0x80000000 else value


def model(case, item_type=4, c_fails=True):
    calls = []
    if case["type"] == item_type:
        calls.append(("class", case["code"]))
        cls = signed32(case["cls"])
    else:
        cls = 0
    if cls < 0 or cls >= signed32(case["count"]):
        return 0, calls
    if case["null_rows"]:
        return 0, calls
    flag = case["flag"] if cls == case["row"] else 1
    if flag == 0:
        return 0, calls
    calls.append(("a", True))
    if case["a"] == 0:
        return 0, calls
    calls.append(("b", True))
    if case["b"] == 0:
        return 0, calls
    calls.append(("c", True))
    if (case["c"] != 0) == c_fails:
        return 0, calls
    return 1, calls


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "type_3_item":
        return model(case, item_type=3)
    if name == "c_inverted":
        return model(case, c_fails=False)
    if name == "row_flag_ignored":
        alt = dict(case, flag=1)
        return model(alt)
    if name == "non_item_uses_class":
        if case["type"] != 4:
            alt = dict(case, type=4)
            return model(alt)
        return model(case)
    raise ValueError(name)


MUTATIONS = {
    "type_3_item": "unit type 3 treated as an item",
    "c_inverted": "FUN_0062a8d0 non-zero accepted",
    "row_flag_ignored": "row byte +8 ignored",
    "non_item_uses_class": "non-item unit looks up its +4 class",
}

BASE = {"type": 4, "code": 0x55, "cls": 2, "count": 6, "row": 2, "flag": 1,
        "null_rows": False, "a": 1, "b": 1, "c": 0}

FIXED_CASES = [
    dict(BASE),
    dict(BASE, type=1, row=0),
    dict(BASE, cls=0, row=0, null_rows=True),
    dict(BASE, type=1, row=0, cls=5),
    dict(BASE, cls=-1),
    dict(BASE, cls=6),
    dict(BASE, flag=0),
        dict(BASE, a=0),
    dict(BASE, b=0),
    dict(BASE, c=1),
]


def make_case(rng):
    return {"type": rng.choice([1, 4, 4, 4]), "code": 0x55, "cls": rng.choice([-1, 0, 2, 5, 6]),
            "count": 6, "row": rng.choice([0, 2, 5]), "flag": rng.choice([0, 1, 1]),
            "null_rows": False, "a": rng.choice([0, 1, 1]),
            "b": rng.choice([0, 1, 1]), "c": rng.choice([0, 0, 1])}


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
