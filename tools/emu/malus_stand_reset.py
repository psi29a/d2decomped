# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_005918d0 (malus_stand_reset) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python malus_stand_reset.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_005918d0

FUN_005918d0 (0x005918d0..0x00591958, 137 bytes) resets the Horadric Malus
quest, EDI the quest record. It answers 0 when the record is closed (byte
+9 == 0). Otherwise it clears data (+0x18) +0x98 and answers 0 when data
byte +1 is 0. Else it sets state 3 (FUN_00544350(record, EDX 3, 0x6e1be4,
0x1c8)), record byte +0x14 = 1, sends the log (FUN_00544300(record, EDX 1,
0, 0x5912e0, 1)) and clears data byte +8. When data byte +1 is 1 and
FUN_00552f60(game +4, EDX 2, data +4) finds an object of class 0x6c, it
sets that object's mode to 0 (FUN_00624690) and answers 1; otherwise data
byte +1 = 0 and it answers 1. The callees are stubbed and recorded.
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
SEED = 718
NAME = "malus_stand_reset"

FUNC = 0x005918D0
SET_STATE = 0x00544350
SEND_LOG = 0x00544300
FIND_UNIT = 0x00552F60
SET_MODE = 0x00624690


class Rig:
    def __init__(self, machine):
        self.machine = machine
        self.case = None
        self.calls = []
        self.record = machine.alloc(0x40)
        self.data = machine.alloc(0xA0)
        self.game = machine.alloc(0x20)
        self.obj = machine.alloc(0x20)
        machine.w32(self.record + 0x18, self.data)
        machine.w32(self.record + 4, self.game)
        machine.hook(SET_STATE, self._state, 2)
        machine.hook(SEND_LOG, self._log, 3)
        machine.hook(FIND_UNIT, self._find, 1)
        machine.hook(SET_MODE, self._mode, 2)

    def reset(self, case):
        self.case = case
        self.calls = []

    def ecx(self, e):
        return e.mu.reg_read(UC_X86_REG_ECX)

    def edx(self, e):
        return e.mu.reg_read(UC_X86_REG_EDX)

    def _state(self, e):
        self.calls.append(("state", self.ecx(e) == self.record, self.edx(e), e.arg(0), e.arg(1)))
        return 0

    def _log(self, e):
        self.calls.append(("log", self.ecx(e) == self.record, self.edx(e), e.arg(0), e.arg(1), e.arg(2),
                           e.read(self.record + 0x14, 1)[0]))
        return 0

    def _find(self, e):
        self.calls.append(("find", self.ecx(e) == self.game, self.edx(e), e.arg(0)))
        return self.obj if self.case["obj"] else 0

    def _mode(self, e):
        self.calls.append(("mode", e.arg(0) == self.obj, e.arg(1)))
        return 0


RIG = None


def setup(machine):
    global RIG
    RIG = Rig(machine)


def run_case(machine, case):
    rig = RIG
    rig.reset(case)
    m = machine
    m.mu.mem_write(rig.record + 9, bytes([case["open"]]))
    m.mu.mem_write(rig.record + 0x14, b"\xee")
    m.mu.mem_write(rig.data + 1, bytes([case["d1"]]))
    m.mu.mem_write(rig.data + 8, b"\xee")
    m.w32(rig.data + 4, case["obj_id"])
    m.w32(rig.data + 0x98, 0xEEEEEEEE)
    m.w32(rig.obj + 4, case["cls"])
    answer = m.call(FUNC, limit=LIMIT, require_return=True, regs={"edi": rig.record})
    after = (m.read(rig.record + 0x14, 1)[0], m.read(rig.data + 1, 1)[0], m.read(rig.data + 8, 1)[0],
             m.r32(rig.data + 0x98))
    return answer & 0xFF, after, list(rig.calls)


def model(case, stand_class=0x6C, state=3):
    calls = []
    before = (0xEE, case["d1"], 0xEE, 0xEEEEEEEE)
    if case["open"] == 0:
        return 0, before, calls
    if case["d1"] == 0:
        return 0, (0xEE, 0, 0xEE, 0), calls
    calls.append(("state", True, state, 0x6E1BE4, 0x1C8))
    calls.append(("log", True, 1, 0, 0x5912E0, 1, 1))
    d1 = case["d1"]
    if d1 == 1:
        calls.append(("find", True, 2, case["obj_id"]))
        if case["obj"] and case["cls"] == stand_class:
            calls.append(("mode", True, 0))
            return 1, (1, d1, 0, 0), calls
        d1 = 0
    return 1, (1, d1, 0, 0), calls


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "class_0x6d":
        return model(case, stand_class=0x6D)
    if name == "state_2":
        return model(case, state=2)
    if name == "d1_cleared_always":
        answer, after, calls = model(case)
        if answer == 1:
            after = (after[0], 0, after[2], after[3])
        return answer, after, calls
    if name == "closed_answers_1":
        answer, after, calls = model(case)
        if case["open"] == 0:
            answer = 1
        return answer, after, calls
    raise ValueError(name)


MUTATIONS = {
    "class_0x6d": "object class 0x6d taken as the stand",
    "state_2": "state 2 set instead of 3",
    "d1_cleared_always": "data byte +1 cleared even when the stand was reset",
    "closed_answers_1": "closed record answers 1",
}

FIXED_CASES = [
    {"open": 0, "d1": 1, "obj": True, "cls": 0x6C, "obj_id": 7},
    {"open": 1, "d1": 0, "obj": True, "cls": 0x6C, "obj_id": 7},
    {"open": 1, "d1": 1, "obj": True, "cls": 0x6C, "obj_id": 7},
    {"open": 1, "d1": 1, "obj": False, "cls": 0x6C, "obj_id": 7},
    {"open": 1, "d1": 1, "obj": True, "cls": 0x6D, "obj_id": 8},
    {"open": 1, "d1": 2, "obj": True, "cls": 0x6C, "obj_id": 7},
    {"open": 2, "d1": 3, "obj": False, "cls": 0, "obj_id": 9},
]


def make_case(rng):
    return {"open": rng.choice([0, 1, 1, 1]), "d1": rng.choice([0, 1, 1, 2]), "obj": rng.random() < 0.7,
            "cls": rng.choice([0x6C, 0x6C, 0x6D]), "obj_id": rng.randrange(1 << 32)}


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
