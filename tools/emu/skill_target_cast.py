# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_004f0160 (skill_target_cast) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python skill_target_cast.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_004f0160

FUN_004f0160 (0x004f0160..0x004f01e3, 132 bytes) is fastcall: ECX the
unit, EDX the skill id, and one stack word (RET 4) passed on. It answers
0 when the skill is negative, not below the Skills.txt count
([DAT_00744304] +0xba0), or its row (0x23c bytes, table +0xb98) is null.
It answers 0 when FUN_004f21b0() is negative or not below the count at
+0xb6c. When the row's signed word +0x10e is positive it calls
FUN_004b9a00(word, 0, 0, 0, 0). Then it calls
cast_to_target_in_range FUN_004c5470(unit, 0x222, skill, arg) and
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
SEED = 707
NAME = "skill_target_cast"

FUNC = 0x004F0160
SKILL_CLASS = 0x004F21B0
SOUND_PLAY = 0x004B9A00
CAST_TARGET = 0x004C5470
TABLES = 0x00744304
ROW = 0x23C


class Rig:
    def __init__(self, machine):
        self.machine = machine
        self.case = None
        self.calls = []
        self.unit = machine.alloc(0x40)
        self.tables = machine.alloc(0xC00)
        self.rows = machine.alloc(ROW * 8)
        machine.hook(SKILL_CLASS, self._cls, 0)
        machine.hook(SOUND_PLAY, self._sound, 3)
        machine.hook(CAST_TARGET, self._cast, 2)

    def _cls(self, engine):
        self.calls.append(("class",))
        return self.case["cls"] & 0xFFFFFFFF

    def _sound(self, engine):
        self.calls.append(("sound", engine.mu.reg_read(UC_X86_REG_ECX), engine.mu.reg_read(UC_X86_REG_EDX),
                           engine.arg(0), engine.arg(1), engine.arg(2)))
        return 0

    def _cast(self, engine):
        self.calls.append(("cast", engine.mu.reg_read(UC_X86_REG_ECX) == self.unit,
                           engine.mu.reg_read(UC_X86_REG_EDX), engine.arg(0), engine.arg(1)))
        return 0


RIG = None


def setup(machine):
    global RIG
    RIG = Rig(machine)


def run_case(machine, case):
    rig = RIG
    rig.case = case
    rig.calls = []
    machine.w32(TABLES, rig.tables)
    machine.w32(rig.tables + 0xBA0, case["count"])
    machine.w32(rig.tables + 0xB6C, case["class_count"])
    machine.w32(rig.tables + 0xB98, 0 if case["null_rows"] else rig.rows)
    for i in range(8):
        machine.mu.mem_write(rig.rows + ROW * i + 0x10E, (0).to_bytes(2, "little"))
    if 0 <= case["skill"] < 8:
        machine.mu.mem_write(rig.rows + ROW * case["skill"] + 0x10E,
                             (case["sound"] & 0xFFFF).to_bytes(2, "little"))
    answer = machine.call(FUNC, case["arg"], ecx=rig.unit, edx=case["skill"] & 0xFFFFFFFF,
                          limit=LIMIT, require_return=True)
    return answer, rig.calls


def signed16(value):
    value &= 0xFFFF
    return value - 0x10000 if value >= 0x8000 else value


def signed32(value):
    value &= 0xFFFFFFFF
    return value - 0x100000000 if value >= 0x80000000 else value


def model(case, missile=0x222, sound_gate=0):
    skill = signed32(case["skill"])
    if skill < 0 or skill >= signed32(case["count"]):
        return 0, []
    if case["null_rows"]:
        return 0, []
    calls = [("class",)]
    cls = signed32(case["cls"])
    if cls < 0 or cls >= signed32(case["class_count"]):
        return 0, calls
    sound = signed16(case["sound"])
    if sound > sound_gate:
        calls.append(("sound", sound, 0, 0, 0, 0))
    calls.append(("cast", True, missile, case["skill"], case["arg"]))
    return 1, calls


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "missile_0x221":
        return model(case, missile=0x221)
    if name == "sound_gate_negative":
        return model(case, sound_gate=-2)
    if name == "class_negative_ok":
        if signed32(case["cls"]) < 0:
            alt = dict(case, cls=0)
            return model(alt)
        return model(case)
    if name == "count_inclusive":
        if signed32(case["skill"]) == signed32(case["count"]) and not case["null_rows"]:
            alt = dict(case, count=case["count"] + 1)
            return model(alt)
        return model(case)
    raise ValueError(name)


MUTATIONS = {
    "missile_0x221": "cast uses missile 0x221",
    "sound_gate_negative": "sound played for word 0",
    "class_negative_ok": "negative FUN_004f21b0 accepted",
    "count_inclusive": "skill equal to the count accepted",
}

BASE = {"skill": 2, "count": 6, "class_count": 4, "cls": 1, "sound": 0, "arg": 9, "null_rows": False}

FIXED_CASES = [
    dict(BASE),
    dict(BASE, sound=5),
    dict(BASE, sound=0xFFFF),
    dict(BASE, skill=-1),
    dict(BASE, skill=6),
    dict(BASE, cls=-1),
    dict(BASE, cls=4),
    dict(BASE, null_rows=True, skill=0),
    dict(BASE, skill=0, sound=1, arg=0x12345678),
]


def make_case(rng):
    return {"skill": rng.choice([-1, 0, 1, 2, 5, 6, 7]), "count": 6, "class_count": 4,
            "cls": rng.choice([-1, 0, 3, 4]), "sound": rng.choice([0, 1, 5, 0xFFFF, 0x8000]),
            "arg": rng.randrange(0, 100), "null_rows": False}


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
