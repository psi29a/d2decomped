# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00588d60 (wussie_cage_portal) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python wussie_cage_portal.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_00588d60

FUN_00588d60 (0x00588d60..0x00588dc3, 100 bytes) is fastcall with the game in
ECX, a player unit in EDX and one stack word, an output pointer (ret 4).
The quest record FUN_00543640(game, 0x20) must be non-null. Then
FUN_00587fc0(record, player) gives the player's slot; a negative slot fails.
Otherwise the slot's byte at data +0xf8 + slot (data = record +0x18) must be
non-zero, and the object FUN_00552f60(game, 2, data +0xec + 4 * slot) must be
found. Then *out = object and the answer is 1; every failing path answers 0
and leaves *out unchanged.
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
SEED = 637
NAME = "wussie_cage_portal"

FUNC = 0x00588D60
QUEST_RECORD = 0x00543640
SLOT_OF = 0x00587FC0
UNIT_FIND = 0x00552F60


class Rig:
    def __init__(self, machine):
        self.machine = machine
        self.case = None
        self.calls = []
        self.game = 0
        self.player = 0
        self.record = machine.alloc(0x20)
        self.data = machine.alloc(0x140)
        self.portal = machine.alloc(0x20)
        machine.hook(QUEST_RECORD, self._record, 0)
        machine.hook(SLOT_OF, self._slot, 0)
        machine.hook(UNIT_FIND, self._unit, 1)

    def _record(self, engine):
        self.calls.append(("record", engine.mu.reg_read(UC_X86_REG_ECX) == self.game,
                           engine.mu.reg_read(UC_X86_REG_EDX)))
        return 0 if self.case["null_record"] else self.record

    def _slot(self, engine):
        self.calls.append(("slot", engine.mu.reg_read(UC_X86_REG_ECX) == self.record,
                           engine.mu.reg_read(UC_X86_REG_EDX) == self.player))
        return self.case["slot"] & 0xFFFFFFFF

    def _unit(self, engine):
        self.calls.append(("unit", engine.mu.reg_read(UC_X86_REG_ECX) == self.game,
                           engine.mu.reg_read(UC_X86_REG_EDX), engine.arg(0)))
        return 0 if self.case["null_unit"] else self.portal


RIG = None


def setup(machine):
    global RIG
    RIG = Rig(machine)


def run_case(machine, case):
    rig = RIG
    rig.case = case
    rig.calls = []
    rig.game = machine.alloc(0x20)
    rig.player = machine.alloc(0x20)
    out = machine.alloc(4)
    machine.w32(out, 0xDEADBEEF)
    machine.w32(rig.record + 0x18, rig.data)
    machine.mu.mem_write(rig.data, bytes(0x140))
    for slot in range(3):
        machine.mu.mem_write(rig.data + 0xF8 + slot, bytes([case["flags"][slot]]))
        machine.w32(rig.data + 0xEC + 4 * slot, case["ids"][slot])
    answer = machine.call(FUNC, out, ecx=rig.game, edx=rig.player, limit=LIMIT, require_return=True)
    return answer, machine.r32(out) == rig.portal, machine.r32(out) == 0xDEADBEEF, rig.calls


def model(case, quest=0x20, flag_base=0xF8, unit_type=2):
    calls = [("record", True, quest)]
    if case["null_record"]:
        return 0, False, True, calls
    calls.append(("slot", True, True))
    slot = case["slot"]
    if slot < 0:
        return 0, False, True, calls
    if case["flags"][slot] == 0 and flag_base == 0xF8:
        return 0, False, True, calls
    if flag_base != 0xF8 and case["flags"][(slot + 1) % 3] == 0:
        return 0, False, True, calls
    calls.append(("unit", True, unit_type, case["ids"][slot]))
    if case["null_unit"]:
        return 0, False, True, calls
    return 1, True, False, calls


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "quest_21":
        return model(case, quest=0x21)
    if name == "unit_type_1":
        return model(case, unit_type=1)
    if name == "next_flag":
        return model(case, flag_base=0xF9)
    if name == "slot_unsigned":
        if case["slot"] < 0 and not case["null_record"]:
            altered = dict(case)
            altered["slot"] = 0
            return model(altered)
        return model(case)
    raise ValueError(name)


MUTATIONS = {
    "quest_21": "quest record 0x21 looked up instead of 0x20",
    "unit_type_1": "portal looked up as unit type 1 instead of 2",
    "next_flag": "flag byte of the next slot tested",
    "slot_unsigned": "negative slot not rejected",
}

FIXED_CASES = [
    {"null_record": True, "slot": 0, "flags": [1, 1, 1], "ids": [10, 11, 12], "null_unit": False},
    {"null_record": False, "slot": -1, "flags": [1, 1, 1], "ids": [10, 11, 12], "null_unit": False},
    {"null_record": False, "slot": 1, "flags": [1, 0, 1], "ids": [10, 11, 12], "null_unit": False},
    {"null_record": False, "slot": 1, "flags": [0, 1, 0], "ids": [10, 11, 12], "null_unit": False},
    {"null_record": False, "slot": 2, "flags": [1, 1, 1], "ids": [10, 11, 12], "null_unit": True},
    {"null_record": False, "slot": 2, "flags": [0, 0, 5], "ids": [10, 11, 77], "null_unit": False},
    {"null_record": False, "slot": 0, "flags": [1, 0, 0], "ids": [33, 11, 12], "null_unit": False},
]


def make_case(rng):
    return {"null_record": rng.random() < 0.15, "slot": rng.choice([-1, -2, 0, 1, 2]),
            "flags": [rng.choice([0, 1, 2]) for _ in range(3)],
            "ids": [rng.randrange(1, 500) for _ in range(3)], "null_unit": rng.random() < 0.25}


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
