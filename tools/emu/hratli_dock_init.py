# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_005b70b0 (hratli_dock_init) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python hratli_dock_init.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_005b70b0

FUN_005b70b0 (0x005b70b0..0x005b711f, 112 bytes) is InitFn 49, which makes
Hratli by the dock. ECX is the preset object. It returns when the quest
FUN_00543640(game, 0xe) is null, or when FUN_00544760(game, 0x10, 0xd) is
nonzero. The quest data is [quest+0x18]; when its byte +0 is set, it
returns if FUN_00552f60(game, 1, [data+0xc]) finds the unit. Otherwise it
calls FUN_005b2f20(game, [object+8], [object+0x14], [object+0x18], 0xfd,
1, -1, 0) and, when that returns a unit, stores [unit+0xc] at data +0xc
and sets data byte +0 to 1. The callees are stubbed and recorded.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
LIMIT = 4000
SEED = 670
NAME = "hratli_dock_init"

FUNC = 0x005B70B0
QUEST_FIND = 0x00543640
BIT_TEST = 0x00544760
UNIT_FIND = 0x00552F60
SPAWN = 0x005B2F20

RIG = None


class Rig:
    def __init__(self, machine):
        self.case = None
        self.game = 0
        self.quest = 0
        self.unit = 0
        self.calls = []
        machine.hook(QUEST_FIND, self._quest, 0)
        machine.hook(BIT_TEST, self._bit, 1)
        machine.hook(UNIT_FIND, self._unit, 1)
        machine.hook(SPAWN, self._spawn, 6)

    def _quest(self, e):
        self.calls.append(("quest", e.mu.reg_read(emu.UC_X86_REG_ECX) == self.game,
                           e.mu.reg_read(emu.UC_X86_REG_EDX)))
        return self.quest if self.case["quest"] else 0

    def _bit(self, e):
        self.calls.append(("bit", e.mu.reg_read(emu.UC_X86_REG_ECX) == self.game,
                           e.mu.reg_read(emu.UC_X86_REG_EDX), e.arg(0)))
        return self.case["bit"]

    def _unit(self, e):
        self.calls.append(("unit", e.mu.reg_read(emu.UC_X86_REG_ECX) == self.game,
                           e.mu.reg_read(emu.UC_X86_REG_EDX), e.arg(0) == self.case["guid"]))
        return self.unit if self.case["found"] else 0

    def _spawn(self, e):
        self.calls.append(("spawn", e.mu.reg_read(emu.UC_X86_REG_ECX) == self.game,
                           e.mu.reg_read(emu.UC_X86_REG_EDX), e.arg(0), e.arg(1),
                           e.arg(2), e.arg(3), e.arg(4), e.arg(5)))
        return self.unit if self.case["spawn"] else 0


def setup(machine):
    global RIG
    RIG = Rig(machine)


def run_case(machine, case):
    rig = RIG
    rig.case = case
    rig.calls = []
    game = machine.alloc(0x40)
    rig.game = game
    obj = machine.alloc(0x40)
    machine.w32(obj, game)
    machine.w32(obj + 8, case["o8"])
    machine.w32(obj + 0x14, case["o14"])
    machine.w32(obj + 0x18, case["o18"])
    quest = machine.alloc(0x40)
    data = machine.alloc(0x20)
    rig.quest = quest
    machine.w32(quest + 0x18, data)
    machine.mu.mem_write(data, bytes([case["made"]]))
    machine.w32(data + 0xC, case["guid"])
    unit = machine.alloc(0x20)
    rig.unit = unit
    machine.w32(unit + 0xC, case["new_guid"])
    machine.call(FUNC, ecx=obj, limit=LIMIT, require_return=True)
    return (machine.read(data, 1)[0], machine.r32(data + 0xC)), rig.calls


def model(case, quest_id=0xE, cls=0xFD):
    calls = [("quest", True, quest_id)]
    state = (case["made"], case["guid"])
    if not case["quest"]:
        return state, calls
    calls.append(("bit", True, 0x10, 0xD))
    if case["bit"] != 0:
        return state, calls
    if case["made"] != 0:
        calls.append(("unit", True, 1, True))
        if case["found"]:
            return state, calls
    calls.append(("spawn", True, case["o8"], case["o14"], case["o18"], cls, 1, 0xFFFFFFFF, 0))
    if case["spawn"]:
        state = (1, case["new_guid"])
    return state, calls


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "quest_f":
        return model(case, quest_id=0xF)
    if name == "class_fc":
        return model(case, cls=0xFC)
    if name == "made_ignored":
        altered = dict(case)
        altered["made"] = 0
        return model(altered)
    if name == "found_ignored":
        altered = dict(case)
        altered["found"] = 0
        return model(altered)
    raise ValueError(name)


MUTATIONS = {
    "quest_f": "quest 0xf looked up",
    "class_fc": "class 0xfc spawned",
    "made_ignored": "made byte not checked",
    "found_ignored": "existing unit not checked",
}

FIXED_CASES = [
    {"quest": 1, "bit": 0, "made": 0, "found": 0, "spawn": 1, "guid": 5, "new_guid": 9, "o8": 1, "o14": 2, "o18": 3},
    {"quest": 0, "bit": 0, "made": 0, "found": 0, "spawn": 1, "guid": 5, "new_guid": 9, "o8": 1, "o14": 2, "o18": 3},
    {"quest": 1, "bit": 1, "made": 0, "found": 0, "spawn": 1, "guid": 5, "new_guid": 9, "o8": 1, "o14": 2, "o18": 3},
    {"quest": 1, "bit": 0, "made": 1, "found": 1, "spawn": 1, "guid": 5, "new_guid": 9, "o8": 1, "o14": 2, "o18": 3},
    {"quest": 1, "bit": 0, "made": 1, "found": 0, "spawn": 1, "guid": 5, "new_guid": 9, "o8": 4, "o14": 5, "o18": 6},
    {"quest": 1, "bit": 0, "made": 0, "found": 0, "spawn": 0, "guid": 5, "new_guid": 9, "o8": 1, "o14": 2, "o18": 3},
    {"quest": 1, "bit": 0, "made": 2, "found": 1, "spawn": 1, "guid": 5, "new_guid": 9, "o8": 1, "o14": 2, "o18": 3},
]


def make_case(rng):
    return {"quest": rng.choice([1, 1, 1, 0]), "bit": rng.choice([0, 0, 1]), "made": rng.choice([0, 1, 2]),
            "found": rng.choice([0, 1]), "spawn": rng.choice([0, 1]), "guid": rng.randrange(1 << 32),
            "new_guid": rng.randrange(1 << 32), "o8": rng.randrange(1 << 32),
            "o14": rng.randrange(1 << 32), "o18": rng.randrange(1 << 32)}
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
