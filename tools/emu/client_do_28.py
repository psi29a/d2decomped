# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_004e3910 (client_do_28) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python client_do_28.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_004e3910

FUN_004e3910 (0x004e3910..0x004e3999, 138 bytes) is the client skill do
function 28, fastcall ECX unit, EDX skill index, one stack word, ret 4. It
answers 0 when the index is negative, not below the Skills count
([0x744304]+0xba0) or the computed Skills row pointer is null. It takes the unit's missile
index with FUN_004f21b0 and answers 0 when that is negative or not below
the Missiles count ([0x744304]+0xb6c). A non-null unit gets flag 0x40 in
+0xc4. When FUN_004c7b20(unit, missile) is 0 it answers 0. Otherwise it
answers 1 when FUN_004c5470(unit, missile, skill, stack word) is non-zero
and 0 when it is 0. The callees are stubbed and recorded.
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
SEED = 719
NAME = "client_do_28"

FUNC = 0x004E3910
MISSILE_OF = 0x004F21B0
CAN_LAUNCH = 0x004C7B20
LAUNCH = 0x004C5470
TABLES = 0x00744304


class Rig:
    def __init__(self, machine):
        self.machine = machine
        self.case = None
        self.calls = []
        self.unit = machine.alloc(0x100)
        self.tables = machine.alloc(0xC00)
        self.rows = machine.alloc(0x23C * 8)
        machine.w32(TABLES, self.tables)
        machine.w32(self.tables + 0xB98, self.rows)
        machine.hook(MISSILE_OF, self._missile, 0)
        machine.hook(CAN_LAUNCH, self._can, 0)
        machine.hook(LAUNCH, self._launch, 2)

    def reset(self, case):
        self.case = case
        self.calls = []

    def ecx(self, e):
        return e.mu.reg_read(UC_X86_REG_ECX)

    def edx(self, e):
        return e.mu.reg_read(UC_X86_REG_EDX)

    def who(self, value):
        """The unit pointer a hook received: the unit, null, or something else."""
        if value == self.unit:
            return "unit"
        if value == 0:
            return "null"
        return "other"

    def _missile(self, e):
        self.calls.append(("missile", self.who(self.ecx(e))))
        return self.case["missile"] & 0xFFFFFFFF

    def _can(self, e):
        self.calls.append(("can", self.who(self.ecx(e)), self.edx(e)))
        return self.case["can"]

    def _launch(self, e):
        self.calls.append(("launch", self.who(self.ecx(e)), self.edx(e), e.arg(0), e.arg(1)))
        return self.case["launch"]


RIG = None


def setup(machine):
    global RIG
    RIG = Rig(machine)


def run_case(machine, case):
    rig = RIG
    rig.reset(case)
    m = machine
    m.w32(rig.tables + 0xBA0, case["skills"])
    m.w32(rig.tables + 0xB6C, case["missiles"])
    m.w32(rig.tables + 0xB98, rig.rows if case["row"] else 0)
    m.w32(rig.unit + 0xC4, 0x11111111)
    unit = rig.unit if case["unit"] else 0
    answer = m.call(FUNC, case["extra"], ecx=unit, edx=case["skill"] & 0xFFFFFFFF, limit=LIMIT, require_return=True,
)
    return answer, m.r32(rig.unit + 0xC4), list(rig.calls)


def model(case, flag=0x40, zero_launch_ok=False):
    calls = []
    flags = 0x11111111
    who = "unit" if case["unit"] else "null"
    skill = case["skill"]
    if skill < 0 or skill >= case["skills"] or (not case["row"] and skill == 0):
        return 0, flags, calls
    calls.append(("missile", who))
    missile = case["missile"]
    if missile < 0 or missile >= case["missiles"]:
        return 0, flags, calls
    if case["unit"]:
        flags |= flag
    calls.append(("can", who, missile))
    if case["can"] == 0:
        return 0, flags, calls
    calls.append(("launch", who, missile, skill, case["extra"]))
    if case["launch"] != 0 or zero_launch_ok:
        return 1, flags, calls
    return 0, flags, calls


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "flag_0x20":
        return model(case, flag=0x20)
    if name == "zero_launch_ok":
        return model(case, zero_launch_ok=True)
    if name == "row_ignored":
        return model(dict(case, row=True))
    if name == "can_ignored":
        return model(dict(case, can=1))
    raise ValueError(name)


MUTATIONS = {
    "flag_0x20": "flag 0x20 set instead of 0x40",
    "zero_launch_ok": "launch result 0 still answers 1",
    "row_ignored": "null Skills table not rejected",
    "can_ignored": "FUN_004c7b20 result ignored",
}

FIXED_CASES = [
    {"skill": -1, "skills": 4, "missiles": 4, "row": True, "missile": 1, "unit": True, "can": 1, "launch": 1, "extra": 5},
    {"skill": 4, "skills": 4, "missiles": 4, "row": True, "missile": 1, "unit": True, "can": 1, "launch": 1, "extra": 5},
    {"skill": 0, "skills": 4, "missiles": 4, "row": False, "missile": 1, "unit": True, "can": 1, "launch": 1, "extra": 5},
    {"skill": 2, "skills": 4, "missiles": 4, "row": True, "missile": -1, "unit": True, "can": 1, "launch": 1, "extra": 5},
    {"skill": 2, "skills": 4, "missiles": 4, "row": True, "missile": 4, "unit": True, "can": 1, "launch": 1, "extra": 5},
    {"skill": 2, "skills": 4, "missiles": 4, "row": True, "missile": 3, "unit": False, "can": 1, "launch": 1, "extra": 5},
    {"skill": 2, "skills": 4, "missiles": 4, "row": True, "missile": 3, "unit": True, "can": 0, "launch": 1, "extra": 5},
    {"skill": 2, "skills": 4, "missiles": 4, "row": True, "missile": 3, "unit": True, "can": 1, "launch": 0, "extra": 6},
    {"skill": 2, "skills": 4, "missiles": 4, "row": True, "missile": 0, "unit": True, "can": 2, "launch": 7, "extra": 6},
]


def make_case(rng):
    return {"skill": rng.choice([-1, 0, 1, 2, 3, 4]), "skills": 4, "missiles": 4, "row": rng.random() < 0.8,
            "missile": rng.choice([-1, 0, 1, 2, 3, 4]), "unit": rng.random() < 0.8, "can": rng.choice([0, 1]),
            "launch": rng.choice([0, 1, 5]), "extra": rng.randrange(1 << 32)}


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
