# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_005ba9e0 (khalim_eye_brain_pickup) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python khalim_eye_brain_pickup.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_005ba9e0

FUN_005ba9e0 (0x005ba9e0..0x005baa65, 134 bytes) is fastcall: ECX the
quest record, EDX an event whose +0 and +0xc are passed to
FUN_00558110. The quest's data is +0x18. FUN_00558110(event, 'j34 ')
adds 1 to data +0x10; FUN_00558110(event, 'g34 ') adds 1 again and makes
the result 1, else 0. When data +0x10 is then 1, record +9 is non-zero
and data +0x15 is non-zero, it clears data +0x15 and record +0x14 and
calls FUN_00544300(record, 3 if the result is 1 else 1, 0, 0x5b9e70, 1).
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
SEED = 711
NAME = "khalim_eye_brain_pickup"

FUNC = 0x005BA9E0
ITEM_MATCH = 0x00558110
QUEST_SEND = 0x00544300


class Rig:
    def __init__(self, machine):
        self.machine = machine
        self.case = None
        self.calls = []
        self.record = machine.alloc(0x40)
        self.data = machine.alloc(0x40)
        self.event = machine.alloc(0x20)
        machine.hook(ITEM_MATCH, self._match, 1)
        machine.hook(QUEST_SEND, self._send, 3)

    def _match(self, engine):
        code = engine.arg(0)
        self.calls.append(("match", engine.mu.reg_read(UC_X86_REG_ECX) == 0xE0E0,
                           engine.mu.reg_read(UC_X86_REG_EDX) == 0xC0C0, code))
        if code == 0x2034336A:
            return self.case["eye"]
        if code == 0x20343367:
            return self.case["brain"]
        return 0

    def _send(self, engine):
        self.calls.append(("send", engine.mu.reg_read(UC_X86_REG_ECX) == self.record,
                           engine.mu.reg_read(UC_X86_REG_EDX), engine.arg(0), engine.arg(1),
                           engine.arg(2)))
        return 0x77


RIG = None


def setup(machine):
    global RIG
    RIG = Rig(machine)


def run_case(machine, case):
    rig = RIG
    rig.case = case
    rig.calls = []
    machine.w32(rig.event, 0xE0E0)
    machine.w32(rig.event + 0xC, 0xC0C0)
    machine.w32(rig.record + 0x18, rig.data)
    machine.mu.mem_write(rig.record + 9, bytes([case["open"]]))
    machine.mu.mem_write(rig.record + 0x14, bytes([0x44]))
    machine.w32(rig.data + 0x10, case["count"])
    machine.mu.mem_write(rig.data + 0x15, bytes([case["pending"]]))
    answer = machine.call(FUNC, ecx=rig.record, edx=rig.event, limit=LIMIT, require_return=True)
    return (answer, rig.calls, machine.r32(rig.data + 0x10), machine.read(rig.data + 0x15, 1)[0],
            machine.read(rig.record + 0x14, 1)[0])


def model(case, eye_code=0x2034336A, three=3):
    calls = [("match", True, True, eye_code)]
    count = case["count"]
    if case["eye"]:
        count = (count + 1) & 0xFFFFFFFF
    calls.append(("match", True, True, 0x20343367))
    result = 0
    if case["brain"]:
        count = (count + 1) & 0xFFFFFFFF
        result = 1
    pending = case["pending"]
    flag14 = 0x44
    answer = result
    if count == 1 and case["open"] != 0 and pending != 0:
        pending = 0
        flag14 = 0
        calls.append(("send", True, three if result else 1, 0, 0x5B9E70, 1))
        answer = 0x77
    return answer, calls, count, pending, flag14


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "eye_code_brain":
        return model(case, eye_code=0x20343367)
    if name == "send_three_is_2":
        return model(case, three=2)
    if name == "count_two_ok":
        if case["count"] + bool(case["eye"]) + bool(case["brain"]) == 2:
            alt = dict(case, count=case["count"] - 1)
            answer, calls, count, pending, flag14 = model(alt)
            return answer, calls, count + 1, pending, flag14
        return model(case)
    if name == "eye_sets_result":
        answer, calls, count, pending, flag14 = model(case)
        if case["eye"] and not case["brain"] and answer == 0:
            return 1, calls, count, pending, flag14
        return answer, calls, count, pending, flag14
    raise ValueError(name)


MUTATIONS = {
    "eye_code_brain": "first match uses the brain code",
    "send_three_is_2": "brain result sends 2 instead of 3",
    "count_two_ok": "count 2 also sends",
    "eye_sets_result": "eye match makes the result 1",
}

BASE = {"eye": 0, "brain": 0, "count": 0, "open": 1, "pending": 1}

FIXED_CASES = [
    dict(BASE, eye=1),
    dict(BASE, brain=1),
    dict(BASE, eye=1, brain=1),
    dict(BASE),
    dict(BASE, brain=1, open=0),
    dict(BASE, brain=1, pending=0),
    dict(BASE, eye=1, count=1),
    dict(BASE, count=1),
    dict(BASE, brain=1, count=5),
]


def make_case(rng):
    return {"eye": rng.choice([0, 1]), "brain": rng.choice([0, 1]),
            "count": rng.choice([0, 0, 1, 2]), "open": rng.choice([0, 1, 1]),
            "pending": rng.choice([0, 1, 1])}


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
