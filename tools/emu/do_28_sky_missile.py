# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_005ca3e0 (do_28_sky_missile) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python do_28_sky_missile.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_005ca3e0

FUN_005ca3e0 (0x005ca3e0..0x005ca46f, 144 bytes) is skill do function 28,
ECX saved, EDX unit, two stack words skill index and extra, ret 8. It
answers 0 when the index is negative, not below the Skills count
([0x744304]+0xba0) or the computed Skills row pointer is null. The signed word row +0x48
must be >= 0 and below the Missiles count ([0x744304]+0xb6c), else it
answers 0. A non-null unit gets flag 0x40 in +0xc4. When
FUN_0056e450(EDX unit, missile) is 0 it answers 0. Otherwise it calls
FUN_0056ede0(ECX saved, EDX unit, index, extra, missile, 0, 0) and answers
1 when that is non-zero, else 0. The callees are stubbed and recorded.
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
SEED = 730
NAME = "do_28_sky_missile"

FUNC = 0x005CA3E0
CAN_CAST = 0x0056E450
CAST = 0x0056EDE0
TABLES = 0x00744304


class Rig:
    def __init__(self, machine):
        self.machine = machine
        self.case = None
        self.calls = []
        self.tables = machine.alloc(0xC00)
        self.rows = machine.alloc(0x23C * 8)
        self.unit = machine.alloc(0x100)
        machine.w32(TABLES, self.tables)
        machine.hook(CAN_CAST, self._can, 1)
        machine.hook(CAST, self._cast, 5)

    def reset(self, case):
        self.case = case
        self.calls = []

    def _can(self, e):
        unit = e.mu.reg_read(UC_X86_REG_EDX)
        self.calls.append(("can", unit == self.unit if self.case["unit"] else unit == 0, e.arg(0)))
        return self.case["can"]

    def _cast(self, e):
        unit = e.mu.reg_read(UC_X86_REG_EDX)
        self.calls.append(("cast", e.mu.reg_read(UC_X86_REG_ECX),
                           unit == self.unit if self.case["unit"] else unit == 0,
                           e.arg(0), e.arg(1), e.arg(2), e.arg(3), e.arg(4)))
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
        m.mu.mem_write(rig.rows + i * 0x23C + 0x48, (case["missile"] & 0xFFFF).to_bytes(2, "little"))
    m.w32(rig.unit + 0xC4, 0x11111111)
    unit = rig.unit if case["unit"] else 0
    answer = m.call(FUNC, case["skill"] & 0xFFFFFFFF, case["extra"], ecx=0x7777, edx=unit,
                    limit=LIMIT, require_return=True)
    return answer, m.r32(rig.unit + 0xC4), list(rig.calls)


def model(case, flag=0x40, zero_ok=False, unsigned_missile=False):
    calls = []
    flags = 0x11111111
    skill = case["skill"]
    if skill < 0 or skill >= 4 or (not case["table"] and skill == 0):
        return 0, flags, calls
    if not case["table"]:
        raise ValueError("nonzero skill index with a null Skills table reads unmapped memory")
    missile = case["missile"]
    if missile >= 0x8000 and not unsigned_missile:
        missile -= 0x10000
    if missile < 0 or missile >= case.get("missiles", 4):
        return 0, flags, calls
    if case["unit"]:
        flags |= flag
    calls.append(("can", True, missile))
    if case["can"] == 0:
        return 0, flags, calls
    calls.append(("cast", 0x7777, True, skill, case["extra"], missile, 0, 0))
    if case["result"] != 0 or zero_ok:
        return 1, flags, calls
    return 0, flags, calls


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "flag_0x20":
        return model(case, flag=0x20)
    if name == "zero_result_ok":
        return model(case, zero_ok=True)
    if name == "can_ignored":
        return model(dict(case, can=1))
    if name == "missile_unsigned":
        return model(case, unsigned_missile=True)
    raise ValueError(name)


MUTATIONS = {
    "flag_0x20": "flag 0x20 set instead of 0x40",
    "zero_result_ok": "FUN_0056ede0 result 0 still answers 1",
    "can_ignored": "FUN_0056e450 result ignored",
    "missile_unsigned": "missile index read as unsigned",
}

BASE = {"skill": 1, "extra": 9, "table": True, "missile": 2, "unit": True, "can": 1, "result": 5}

FIXED_CASES = [
    dict(BASE, missile=0xFFFF, missiles=0x10000),
    dict(BASE),
    dict(BASE, skill=-1),
    dict(BASE, skill=4),
    dict(BASE, skill=0, table=False),
    dict(BASE, missile=0xFFFF),
    dict(BASE, missile=4),
    dict(BASE, unit=False),
    dict(BASE, can=0),
    dict(BASE, result=0),
    dict(BASE, missile=3, result=0xFFFFFFFF),
]


def make_case(rng):
    return {"skill": rng.choice([-1, 0, 1, 2, 3, 4]), "extra": rng.randrange(1 << 32), "table": True,
            "missile": rng.choice([0, 1, 2, 3, 4, 0xFFFF]), "unit": rng.random() < 0.8,
            "can": rng.choice([0, 1]), "result": rng.choice([0, 1, 5])}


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
