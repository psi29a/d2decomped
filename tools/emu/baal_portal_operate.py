# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0058e6a0 (baal_portal_operate) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python baal_portal_operate.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_0058e6a0

FUN_0058e6a0 (0x0058e6a0..0x0058e707, 104 bytes) is fastcall with the
operate context in ECX: game at +0, unit at +8. It answers 0. The quest
record FUN_00543640(game, 0x24) and the unit's room FUN_00620bb0(unit) must
both be non-null. When the room's level FUN_0061a1b0(room) is 0x83 (the
Throne of Destruction), the portal leads on only if the record's data
(+0x18) byte +0x86 is 1: then FUN_0053aec0(game, unit, 0x84, 0xb). On any
other level it sends the unit back with FUN_0053aec0(game, unit, 0x83, 0).
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
LIMIT = 2000
SEED = 648
NAME = "baal_portal_operate"

FUNC = 0x0058E6A0
QUEST_RECORD = 0x00543640
UNIT_ROOM = 0x00620BB0
ROOM_LEVEL = 0x0061A1B0
LEVEL_WARP = 0x0053AEC0


class Rig:
    def __init__(self, machine):
        self.case = None
        self.calls = []
        self.game = 0
        self.unit = 0
        self.record = machine.alloc(0x20)
        self.data = machine.alloc(0x100)
        self.room = machine.alloc(0x20)
        machine.hook(QUEST_RECORD, self._record, 0)
        machine.hook(UNIT_ROOM, self._room, 1)
        machine.hook(ROOM_LEVEL, self._level, 1)
        machine.hook(LEVEL_WARP, self._warp, 2)

    def _record(self, engine):
        self.calls.append(("record", engine.mu.reg_read(UC_X86_REG_ECX) == self.game,
                           engine.mu.reg_read(UC_X86_REG_EDX)))
        return 0 if self.case["null_record"] else self.record

    def _room(self, engine):
        self.calls.append(("room", engine.arg(0) == self.unit))
        return 0 if self.case["null_room"] else self.room

    def _level(self, engine):
        self.calls.append(("level", engine.arg(0) == self.room))
        return self.case["level"]

    def _warp(self, engine):
        self.calls.append(("warp", engine.mu.reg_read(UC_X86_REG_ECX) == self.game,
                           engine.mu.reg_read(UC_X86_REG_EDX) == self.unit, engine.arg(0), engine.arg(1)))
        return 0


RIG = None


def setup(machine):
    global RIG
    RIG = Rig(machine)


def run_case(machine, case):
    rig = RIG
    rig.case = case
    rig.calls = []
    rig.game = machine.alloc(0x20)
    rig.unit = machine.alloc(0x20)
    context = machine.alloc(0x10)
    machine.w32(context, rig.game)
    machine.w32(context + 8, rig.unit)
    machine.w32(rig.record + 0x18, rig.data)
    machine.mu.mem_write(rig.data + 0x86, bytes([case["flag"]]))
    answer = machine.call(FUNC, ecx=context, limit=LIMIT, require_return=True)
    return answer, rig.calls


def model(case, quest=0x24, throne=0x83, flag_value=1):
    calls = [("record", True, quest)]
    if case["null_record"]:
        return 0, calls
    calls.append(("room", True))
    if case["null_room"]:
        return 0, calls
    calls.append(("level", True))
    if case["level"] == throne:
        if case["flag"] != flag_value:
            return 0, calls
        calls.append(("warp", True, True, 0x84, 0xB))
    else:
        calls.append(("warp", True, True, 0x83, 0))
    return 0, calls


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "quest_23":
        return model(case, quest=0x23)
    if name == "throne_84":
        return model(case, throne=0x84)
    if name == "flag_nonzero":
        if case["flag"] not in (0, 1):
            altered = dict(case)
            altered["flag"] = 1
            return model(altered)
        return model(case)
    if name == "warp_kind_0":
        answer, calls = model(case)
        calls = [call if call[0] != "warp" or call[3] != 0x84 else ("warp", True, True, 0x84, 0) for call in calls]
        return answer, calls
    raise ValueError(name)


MUTATIONS = {
    "quest_23": "quest record 0x23 looked up instead of 0x24",
    "throne_84": "level 0x84 taken as the Throne",
    "flag_nonzero": "any non-zero data byte +0x86 lets the portal lead on",
    "warp_kind_0": "portal to the Chamber uses kind 0 instead of 0xb",
}

FIXED_CASES = [
    {"null_record": True, "null_room": False, "level": 0x83, "flag": 1},
    {"null_record": False, "null_room": True, "level": 0x83, "flag": 1},
    {"null_record": False, "null_room": False, "level": 0x83, "flag": 1},
    {"null_record": False, "null_room": False, "level": 0x83, "flag": 0},
    {"null_record": False, "null_room": False, "level": 0x83, "flag": 2},
    {"null_record": False, "null_room": False, "level": 0x84, "flag": 0},
    {"null_record": False, "null_room": False, "level": 0x80, "flag": 1},
]


def make_case(rng):
    return {"null_record": rng.random() < 0.15, "null_room": rng.random() < 0.15,
            "level": rng.choice([0x83, 0x83, 0x84, 0x82, 1]), "flag": rng.choice([0, 1, 1, 2, 0xFF])}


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
