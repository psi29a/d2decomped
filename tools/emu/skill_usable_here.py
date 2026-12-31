# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_004c8350 (skill_usable_here) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python skill_usable_here.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_004c8350

FUN_004c8350 (0x004c8350..0x004c83ba, 107 bytes) takes the skill id in EAX
and three stack words (ret 0xc): a unit, x and y. It answers 0 when the
skill id is negative or not below the Skills count at [0x744304]+0xba0
(signed), or when the row [0x744304]+0xb98 + 0x23c * id is null. The unit's
room FUN_00620bb0(unit) must be non-null, and so must the room at the point
FUN_00463740(room, x, y). When the row's byte +5 lacks bit 0 (mask
DAT_006ce268) and that room is in town (FUN_0061ab00), it answers 0;
otherwise 1.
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
SEED = 654
NAME = "skill_usable_here"

FUNC = 0x004C8350
UNIT_ROOM = 0x00620BB0
ROOM_AT_POINT = 0x00463740
ROOM_IN_TOWN = 0x0061AB00
DATA_TABLES = 0x00744304
STRIDE = 0x23C
ROWS = 6


class Rig:
    def __init__(self, machine):
        self.case = None
        self.calls = []
        self.unit = 0
        self.room = machine.alloc(0x20)
        self.spot = machine.alloc(0x20)
        self.tables = machine.alloc(0xC00)
        self.rows = machine.alloc(STRIDE * ROWS)
        machine.hook(UNIT_ROOM, self._room, 1)
        machine.hook(ROOM_AT_POINT, self._spot, 1)
        machine.hook(ROOM_IN_TOWN, self._town, 1)

    def _room(self, engine):
        self.calls.append(("room", engine.arg(0) == self.unit))
        return 0 if self.case["null_room"] else self.room

    def _spot(self, engine):
        self.calls.append(("spot", engine.mu.reg_read(UC_X86_REG_ECX) == self.room,
                           engine.mu.reg_read(UC_X86_REG_EDX), engine.arg(0)))
        return 0 if self.case["null_spot"] else self.spot

    def _town(self, engine):
        self.calls.append(("town", engine.arg(0) == self.spot))
        return self.case["town"]


RIG = None


def setup(machine):
    global RIG
    RIG = Rig(machine)
    machine.w32(DATA_TABLES, RIG.tables)


def run_case(machine, case):
    rig = RIG
    rig.case = case
    rig.calls = []
    rig.unit = machine.alloc(0x40)
    machine.w32(rig.tables + 0xBA0, case["count"])
    machine.w32(rig.tables + 0xB98, 0 if case["null_rows"] else rig.rows)
    machine.mu.mem_write(rig.rows, bytes(STRIDE * ROWS))
    for index, value in enumerate(case["byte5"]):
        machine.mu.mem_write(rig.rows + STRIDE * index + 5, bytes([value]))
    answer = machine.call(FUNC, rig.unit, case["x"], case["y"], limit=LIMIT, require_return=True,
                          regs={"eax": case["skill"]})
    return answer, rig.calls


def model(case, mask=1, stride=STRIDE, row_shift=0):
    calls = []
    skill = case["skill"]
    signed = skill - 0x100000000 if skill >= 0x80000000 else skill
    count = case["count"]
    count = count - 0x100000000 if count >= 0x80000000 else count
    if signed < 0 or signed >= count:
        return 0, calls
    if case["null_rows"]:
        if skill == 0:
            return 0, calls
        row_byte = 0
    else:
        row_byte = case["byte5"][(skill * stride) // STRIDE + row_shift]
    calls.append(("room", True))
    if case["null_room"]:
        return 0, calls
    calls.append(("spot", True, case["x"], case["y"]))
    if case["null_spot"]:
        return 0, calls
    if (row_byte & mask) == 0:
        calls.append(("town", True))
        if case["town"] != 0:
            return 0, calls
    return 1, calls


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "mask_bit1":
        return model(case, mask=2)
    if name == "previous_row":
        return model(case, stride=STRIDE, row_shift=-1)
    if name == "town_allowed":
        altered = dict(case)
        altered["town"] = 0
        return model(altered)
    if name == "count_exclusive_off":
        skill = case["skill"]
        if skill == case["count"]:
            altered = dict(case)
            altered["count"] = case["count"] + 1
            altered["byte5"] = list(case["byte5"]) + [1]
            return model(altered)
        return model(case)
    raise ValueError(name)


MUTATIONS = {
    "mask_bit1": "row byte +5 bit 1 tested instead of bit 0",
    "previous_row": "byte +5 of the previous Skills row tested",
    "town_allowed": "town room not refused for a skill without bit 0",
    "count_exclusive_off": "skill id equal to the count accepted",
}

FIXED_CASES = [
    {"skill": 0xFFFFFFFF, "count": 6, "null_rows": False, "byte5": [1, 1, 1, 1, 1, 1], "null_room": False,
     "null_spot": False, "town": 0, "x": 5, "y": 6},
    {"skill": 6, "count": 6, "null_rows": False, "byte5": [1, 1, 1, 1, 1, 1], "null_room": False,
     "null_spot": False, "town": 0, "x": 5, "y": 6},
    {"skill": 0, "count": 6, "null_rows": True, "byte5": [1, 1, 1, 1, 1, 1], "null_room": False,
     "null_spot": False, "town": 0, "x": 5, "y": 6},
    {"skill": 2, "count": 6, "null_rows": False, "byte5": [1, 1, 1, 1, 1, 1], "null_room": True,
     "null_spot": False, "town": 0, "x": 5, "y": 6},
    {"skill": 2, "count": 6, "null_rows": False, "byte5": [1, 1, 1, 1, 1, 1], "null_room": False,
     "null_spot": True, "town": 0, "x": 5, "y": 6},
    {"skill": 2, "count": 6, "null_rows": False, "byte5": [1, 1, 0, 1, 1, 1], "null_room": False,
     "null_spot": False, "town": 1, "x": 5, "y": 6},
    {"skill": 2, "count": 6, "null_rows": False, "byte5": [1, 1, 0, 1, 1, 1], "null_room": False,
     "null_spot": False, "town": 0, "x": 5, "y": 6},
    {"skill": 2, "count": 6, "null_rows": False, "byte5": [1, 1, 2, 1, 1, 1], "null_room": False,
     "null_spot": False, "town": 1, "x": 5, "y": 6},
    {"skill": 3, "count": 6, "null_rows": False, "byte5": [0, 0, 0, 1, 0, 0], "null_room": False,
     "null_spot": False, "town": 1, "x": 7, "y": 8},
    {"skill": 5, "count": 6, "null_rows": False, "byte5": [1, 1, 1, 1, 1, 3], "null_room": False,
     "null_spot": False, "town": 1, "x": 7, "y": 8},
]


def make_case(rng):
    return {"skill": rng.choice([0, 1, 2, 3, 4, 5, 6, 0xFFFFFFFF]), "count": 6, "null_rows": False,
            "byte5": [rng.choice([0, 1, 2, 3]) for _ in range(ROWS)], "null_room": rng.random() < 0.15,
            "null_spot": rng.random() < 0.15, "town": rng.choice([0, 1]), "x": rng.randrange(0, 50),
            "y": rng.randrange(0, 50)}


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
