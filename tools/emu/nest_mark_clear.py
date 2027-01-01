# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_004e1090 (nest_mark_clear) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python nest_mark_clear.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_004e1090

FUN_004e1090 (0x004e1090..0x004e1113, 132 bytes) takes the unit in ECX
and one stack word (RET 4), which is not read. It takes the unit's owner FUN_00620250(unit). With no
owner it answers 0. It reads the owner's position FUN_006444d0 and
FUN_00644500 and answers 0 when either is 0. Otherwise it calls
FUN_006445a0(owner, 0) and FUN_006445e0(owner, 0), finds the room
FUN_00463740(FUN_00620bb0(unit, arg), x) and answers 0 when there is
none. Then FUN_0064ec10(room, x, y, 1, 0x100) removes the mark and it
answers 1.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
LIMIT = 20000
SEED = 706
NAME = "nest_mark_clear"

FUNC = 0x004E1090
UNIT_OWNER = 0x00620250
OWNER_X = 0x006444D0
OWNER_Y = 0x00644500
OWNER_A = 0x006445A0
OWNER_B = 0x006445E0
UNIT_ROOM = 0x00620BB0
ROOM_AT = 0x00463740
MARK_REMOVE = 0x0064EC10


class Rig:
    def __init__(self, machine):
        self.machine = machine
        self.case = None
        self.calls = []
        self.unit = machine.alloc(0x40)
        self.owner = machine.alloc(0x40)
        machine.hook(UNIT_OWNER, self._owner, 1)
        machine.hook(OWNER_X, self._x, 1)
        machine.hook(OWNER_Y, self._y, 1)
        machine.hook(OWNER_A, self._a, 2)
        machine.hook(OWNER_B, self._b, 2)
        machine.hook(UNIT_ROOM, self._room, 1)
        machine.hook(ROOM_AT, self._at, 1)
        machine.hook(MARK_REMOVE, self._mark, 5)

    def _owner(self, engine):
        self.calls.append(("owner", engine.arg(0) == self.unit))
        return 0 if self.case["owner_null"] else self.owner

    def _x(self, engine):
        self.calls.append(("x", engine.arg(0) == self.owner))
        return self.case["x"]

    def _y(self, engine):
        self.calls.append(("y", engine.arg(0) == self.owner))
        return self.case["y"]

    def _a(self, engine):
        self.calls.append(("a", engine.arg(0) == self.owner, engine.arg(1)))
        return 0

    def _b(self, engine):
        self.calls.append(("b", engine.arg(0) == self.owner, engine.arg(1)))
        return 0

    def _room(self, engine):
        self.calls.append(("room", engine.arg(0) == self.unit, engine.mu.reg_read(UC_X86_REG_ECX) == self.unit))
        return 0x7000

    def _at(self, engine):
        self.calls.append(("at", engine.mu.reg_read(UC_X86_REG_ECX), engine.mu.reg_read(UC_X86_REG_EDX),
                           engine.arg(0)))
        return 0 if self.case["room_null"] else 0x7100

    def _mark(self, engine):
        self.calls.append(("mark",) + tuple(engine.arg(i) for i in range(5)))
        return 0


RIG = None


def setup(machine):
    global RIG
    RIG = Rig(machine)


def run_case(machine, case):
    rig = RIG
    rig.case = case
    rig.calls = []
    answer = machine.call(FUNC, case["arg"], ecx=rig.unit, limit=LIMIT, require_return=True)
    return answer, rig.calls


def model(case, flag=0x100):
    calls = [("owner", True)]
    if case["owner_null"]:
        return 0, calls
    calls.append(("x", True))
    calls.append(("y", True))
    if case["x"] == 0 or case["y"] == 0:
        return 0, calls
    calls.append(("a", True, 0))
    calls.append(("b", True, 0))
    calls.append(("room", True, True))
    calls.append(("at", 0x7000, case["x"], case["y"]))
    if case["room_null"]:
        return 0, calls
    calls.append(("mark", 0x7100, case["x"], case["y"], 1, flag))
    return 1, calls


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "flag_0x80":
        return model(case, flag=0x80)
    if name == "y_zero_allowed":
        if not case["owner_null"] and case["x"] != 0 and case["y"] == 0:
            answer, calls = model(dict(case, y=1))
            fixed = []
            for c in calls:
                c = list(c)
                if c[0] == "at":
                    c[3] = 0
                if c[0] == "mark":
                    c[3] = 0
                fixed.append(tuple(c))
            return answer, fixed
        return model(case)
    if name == "room_null_ok":
        if not case["owner_null"] and case["x"] and case["y"] and case["room_null"]:
            answer, calls = model(case)
            calls.append(("mark", 0, case["x"], case["y"], 1, 0x100))
            return 1, calls
        return model(case)
    if name == "owner_b_skipped":
        answer, calls = model(case)
        return answer, [c for c in calls if c[0] != "b"]
    raise ValueError(name)


MUTATIONS = {
    "flag_0x80": "mark 0x80 removed instead of 0x100",
    "y_zero_allowed": "owner y 0 still clears the mark",
    "room_null_ok": "no room still answers 1",
    "owner_b_skipped": "FUN_006445e0 not called",
}

BASE = {"arg": 0, "owner_null": False, "x": 30, "y": 40, "room_null": False}

FIXED_CASES = [
    dict(BASE),
    dict(BASE, arg=5),
    dict(BASE, owner_null=True),
    dict(BASE, x=0),
    dict(BASE, y=0),
    dict(BASE, room_null=True),
]


def make_case(rng):
    return {"arg": rng.choice([0, 0, 3]), "owner_null": rng.random() < 0.15,
            "x": rng.choice([0, 30, 31]), "y": rng.choice([0, 40, 41]),
            "room_null": rng.random() < 0.2}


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
