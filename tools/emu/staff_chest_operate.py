# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00545850 (staff_chest_operate) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python staff_chest_operate.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_00545850

FUN_00545850 (0x00545850..0x005458d9, 138 bytes) operates the staff chest,
ECX the quest context. When the object (context +4) exists and its mode
(+0x10) is not 0 it answers 0. Otherwise it calls FUN_00620870(object,
&local), takes the chest record FUN_00640e90(context +0x10) and, when
record byte +0x140 is set, sets mode 1 (FUN_00624690) and schedules event
1 at (record +0xdc >> 8) + game (+0) +0xa8 with FUN_005417d0(ECX game,
EDX object, 1, delay, 0, 0). Otherwise it sets mode 2. A non-null object
loses flag 2 in +0xc4. It answers 1. The callees are stubbed and recorded.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_EBP, UC_X86_REG_ECX, UC_X86_REG_EDX

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
LIMIT = 4000
SEED = 720
NAME = "staff_chest_operate"

FUNC = 0x00545850
GET_POS = 0x00620870
CHEST_RECORD = 0x00640E90
SET_MODE = 0x00624690
SCHEDULE = 0x005417D0


def frame_pointer(engine, value):
    offset = value - engine.mu.reg_read(UC_X86_REG_EBP)
    labels = {
        -0x8: "frame-0x8",
    }
    return labels.get(offset, value)


class Rig:
    def __init__(self, machine):
        self.machine = machine
        self.case = None
        self.calls = []
        self.ctx = machine.alloc(0x20)
        self.game = machine.alloc(0x100)
        self.obj = machine.alloc(0x100)
        self.rec = machine.alloc(0x200)
        machine.w32(self.ctx, self.game)
        machine.w32(self.ctx + 0x10, 0x4242)
        machine.hook(GET_POS, self._pos, 2)
        machine.hook(CHEST_RECORD, self._record, 1)
        machine.hook(SET_MODE, self._mode, 2)
        machine.hook(SCHEDULE, self._schedule, 4)

    def reset(self, case):
        self.case = case
        self.calls = []

    def ecx(self, e):
        return e.mu.reg_read(UC_X86_REG_ECX)

    def edx(self, e):
        return e.mu.reg_read(UC_X86_REG_EDX)

    def obj_arg(self, case_has, value):
        return value == self.obj if case_has else value == 0

    def _pos(self, e):
        self.calls.append(("pos", self.obj_arg(self.case["obj"], e.arg(0)),
                           frame_pointer(e, e.arg(1))))
        return 0

    def _record(self, e):
        self.calls.append(("record", e.arg(0)))
        return self.rec

    def _mode(self, e):
        self.calls.append(("mode", self.obj_arg(self.case["obj"], e.arg(0)), e.arg(1)))
        return 0

    def _schedule(self, e):
        self.calls.append(("schedule", self.ecx(e) == self.game, self.obj_arg(self.case["obj"], self.edx(e)),
                           e.arg(0), e.arg(1), e.arg(2), e.arg(3)))
        return 0


RIG = None


def setup(machine):
    global RIG
    RIG = Rig(machine)


def run_case(machine, case):
    rig = RIG
    rig.reset(case)
    m = machine
    m.w32(rig.ctx + 4, rig.obj if case["obj"] else 0)
    m.w32(rig.obj + 0x10, case["mode"])
    m.w32(rig.obj + 0xC4, 0x11111117)
    m.mu.mem_write(rig.rec + 0x140, bytes([case["flag"]]))
    m.w32(rig.rec + 0xDC, case["dc"])
    m.w32(rig.game + 0xA8, case["now"])
    answer = m.call(FUNC, ecx=rig.ctx, limit=LIMIT, require_return=True)
    return answer, m.r32(rig.obj + 0xC4), list(rig.calls)


def model(case, busy_mode=1, idle_mode=2, shift=8):
    calls = []
    flags = 0x11111117
    if case["obj"] and case["mode"] != 0:
        return 0, flags, calls
    calls.append(("pos", True, "frame-0x8"))
    calls.append(("record", 0x4242))
    if case["flag"] != 0:
        calls.append(("mode", True, busy_mode))
        delay = ((case["dc"] >> shift) + case["now"]) & 0xFFFFFFFF
        calls.append(("schedule", True, True, 1, delay, 0, 0))
    else:
        calls.append(("mode", True, idle_mode))
    if case["obj"]:
        flags &= ~2
    return 1, flags, calls


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "modes_swapped":
        return model(case, busy_mode=2, idle_mode=1)
    if name == "delay_shift_4":
        return model(case, shift=4)
    if name == "busy_ignored":
        return model(dict(case, mode=0))
    if name == "flag_kept":
        answer, flags, calls = model(case)
        return answer, 0x11111117, calls
    raise ValueError(name)


MUTATIONS = {
    "modes_swapped": "modes 1 and 2 swapped",
    "delay_shift_4": "record +0xdc shifted by 4 instead of 8",
    "busy_ignored": "object mode +0x10 ignored",
    "flag_kept": "flag 2 of object +0xc4 not cleared",
}

FIXED_CASES = [
    {"obj": True, "mode": 1, "flag": 1, "dc": 0x1234, "now": 100},
    {"obj": True, "mode": 0, "flag": 1, "dc": 0x1234, "now": 100},
    {"obj": True, "mode": 0, "flag": 0, "dc": 0x1234, "now": 100},
    {"obj": False, "mode": 1, "flag": 1, "dc": 0xFF00, "now": 0xFFFFFF00},
    {"obj": False, "mode": 3, "flag": 0, "dc": 0, "now": 5},
    {"obj": True, "mode": 0, "flag": 2, "dc": 0x10, "now": 1},
]


def make_case(rng):
    return {"obj": rng.random() < 0.7, "mode": rng.choice([0, 0, 1, 2]), "flag": rng.choice([0, 1, 2]),
            "dc": rng.randrange(1 << 32), "now": rng.randrange(1 << 32)}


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
