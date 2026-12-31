# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_005c8fa0 (srv_mana_missile) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python srv_mana_missile.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_005c8fa0

FUN_005c8fa0 (0x005c8fa0..0x005c902c, 141 bytes) is a server skill start
function, ECX saved, EDX unit, two stack words skill index and extra,
ret 8. It answers 0 when the index is negative, not below the Skills count
([0x744304]+0xba0) or the computed Skills row pointer is null. Unless FUN_00639df0(unit,
0xc) is non-zero, the unit's mana FUN_00625480(unit, 8, 0) must be at
least the signed word row +0x184 shifted left by 8, else it answers 0.
The signed word row +0x48 must be >= 0 and below the Missiles count
([0x744304]+0xb6c), else it answers 0. Otherwise it answers
FUN_005c8e30(ECX saved, EDX unit, index, extra, missile). The callees are
stubbed and recorded.
Nonzero skill indices with a null Skills table read unmapped memory and are
outside the supported test cases.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
LIMIT = 4000
SEED = 725
NAME = "srv_mana_missile"

FUNC = 0x005C8FA0
HAS_STATE = 0x00639DF0
GET_STAT = 0x00625480
START = 0x005C8E30
TABLES = 0x00744304


class Rig:
    def __init__(self, machine):
        self.machine = machine
        self.case = None
        self.calls = []
        self.tables = machine.alloc(0xC00)
        self.rows = machine.alloc(0x23C * 8)
        self.unit = machine.alloc(0x20)
        machine.w32(TABLES, self.tables)
        machine.hook(HAS_STATE, self._state, 2)
        machine.hook(GET_STAT, self._stat, 3)
        machine.hook(START, self._start, 3)

    def reset(self, case):
        self.case = case
        self.calls = []

    def _state(self, e):
        self.calls.append(("state", e.arg(0) == self.unit, e.arg(1)))
        return self.case["state"]

    def _stat(self, e):
        self.calls.append(("stat", e.arg(0) == self.unit, e.arg(1), e.arg(2)))
        return self.case["mana"] & 0xFFFFFFFF

    def _start(self, e):
        self.calls.append(("start", e.mu.reg_read(UC_X86_REG_ECX), e.mu.reg_read(UC_X86_REG_EDX) == self.unit,
                           e.arg(0), e.arg(1), e.arg(2)))
        return self.case["result"]


RIG = None


def setup(machine):
    global RIG
    RIG = Rig(machine)


def run_case(machine, case):
    rig = RIG
    rig.reset(case)
    m = machine
    m.w32(rig.tables + 0xBA0, 4)
    m.w32(rig.tables + 0xB6C, case.get("missiles", 4))
    m.w32(rig.tables + 0xB98, rig.rows if case["table"] else 0)
    for i in range(4):
        m.mu.mem_write(rig.rows + i * 0x23C + 0x184, (case["cost"] & 0xFFFF).to_bytes(2, "little"))
        m.mu.mem_write(rig.rows + i * 0x23C + 0x48, (case["missile"] & 0xFFFF).to_bytes(2, "little"))
    answer = m.call(FUNC, case["skill"] & 0xFFFFFFFF, case["extra"], ecx=0x7777, edx=rig.unit,
                    limit=LIMIT, require_return=True)
    return answer, list(rig.calls)


def model(case, shift=8, signed_cost=True, unsigned_missile=False):
    calls = []
    skill = case["skill"]
    if skill < 0 or skill >= 4 or (not case["table"] and skill == 0):
        return 0, calls
    if not case["table"]:
        raise ValueError("nonzero skill index with a null Skills table reads unmapped memory")
    calls.append(("state", True, 0xC))
    if case["state"] == 0:
        calls.append(("stat", True, 8, 0))
        cost = case["cost"]
        if signed_cost and cost >= 0x8000:
            cost -= 0x10000
        mana = case["mana"]
        if mana >= 0x80000000:
            mana -= 1 << 32
        if mana < ((cost << shift) & 0xFFFFFFFF if shift == 8 and cost >= 0 else cost << shift):
            if not (shift == 8 and cost < 0 and mana >= cost << shift):
                return 0, calls
    missile = case["missile"]
    if missile >= 0x8000 and not unsigned_missile:
        missile -= 0x10000
    if missile < 0 or missile >= case.get("missiles", 4):
        return 0, calls
    calls.append(("start", 0x7777, True, skill, case["extra"], missile))
    return case["result"], calls


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "cost_shift_7":
        return model(case, shift=7)
    if name == "cost_unsigned":
        return model(case, signed_cost=False)
    if name == "state_ignored":
        return model(dict(case, state=0))
    if name == "missile_unsigned":
        return model(case, unsigned_missile=True)
    raise ValueError(name)


MUTATIONS = {
    "cost_shift_7": "mana cost shifted by 7 instead of 8",
    "cost_unsigned": "mana cost read as unsigned",
    "state_ignored": "FUN_00639df0 result ignored, mana always checked",
    "missile_unsigned": "missile index read as unsigned",
}

BASE = {"skill": 1, "extra": 9, "table": True, "state": 0, "mana": 0x1000, "cost": 0x10, "missile": 2, "result": 5}

FIXED_CASES = [
    dict(BASE, missile=0xFFFF, missiles=0x10000),
    dict(BASE),
    dict(BASE, skill=-1),
    dict(BASE, skill=4),
    dict(BASE, skill=0, table=False),
    dict(BASE, mana=0xFFF),
    dict(BASE, mana=0x1000, cost=0x10, state=1),
    dict(BASE, state=1, mana=0),
    dict(BASE, cost=0xFFFF, mana=0),
    dict(BASE, missile=-1 & 0xFFFF),
    dict(BASE, missile=4),
    dict(BASE, missile=0xFFFF, state=1),
    dict(BASE, mana=0x7FFFFFFF, cost=0x7FFF),
]


def make_case(rng):
    return {"skill": rng.choice([-1, 0, 1, 2, 3, 4]), "extra": rng.randrange(1 << 32),
            "table": True, "state": rng.choice([0, 0, 1]),
            "mana": rng.choice([0, 0xFFF, 0x1000, 0x1001, 0x7FFFFFFF, 0xFFFFFF00, rng.randrange(1 << 32)]),
            "cost": rng.choice([0x10, 0, 0xFFFF, 0x8000, rng.randrange(1 << 16)]),
            "missile": rng.choice([0, 1, 2, 3, 4, 0xFFFF]), "result": rng.randrange(1 << 32)}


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
