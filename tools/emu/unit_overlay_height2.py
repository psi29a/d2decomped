# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_006223a0 (unit_overlay_height2) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python unit_overlay_height2.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_006223a0

FUN_006223a0 (0x006223a0..0x006223e9, 74 bytes) takes one stack word, a unit
(ret 4). A null unit counts as type 6. A player (type 0) answers 1. A
monster (type 1) looks its class, the dword at +4, up with FUN_00451fe0; a
null row answers 0, else the byte at row +0xc minus 1 (the Height2 class).
Another type answers 0.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
LIMIT = 2000
SEED = 582
NAME = "unit_overlay_height2"

FUNC = 0x006223A0
ROW_OF_CLASS = 0x00451FE0


class Rig:
    def __init__(self, machine):
        self.case = None
        self.calls = []
        self.row = machine.alloc(0x20)
        machine.hook(ROW_OF_CLASS, self._row, 0)

    def _row(self, e):
        self.calls.append(e.mu.reg_read(UC_X86_REG_ECX))
        return 0 if self.case["null_row"] else self.row


RIG = None


def setup(machine):
    global RIG
    RIG = Rig(machine)


def run_case(machine, case):
    rig = RIG
    rig.case = case
    rig.calls = []
    unit = 0
    if not case["null_unit"]:
        unit = machine.alloc(0x20)
        machine.w32(unit, case["type"])
        machine.w32(unit + 4, case["cls"])
    machine.mu.mem_write(rig.row + 0x0C, bytes([case["height2"]]))
    eax = machine.call(FUNC, unit, limit=LIMIT, require_return=True)
    return eax, rig.calls


def model(case, player_answer=1, minus=1):
    if case["null_unit"]:
        return 0, []
    if case["type"] == 0:
        return player_answer, []
    if case["type"] != 1:
        return 0, []
    calls = [case["cls"]]
    if case["null_row"]:
        return 0, calls
    return (case["height2"] - minus) & 0xFFFFFFFF, calls


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "player_0":
        return model(case, player_answer=0)
    if name == "no_minus":
        return model(case, minus=0)
    if name == "type_2_monster":
        c = dict(case)
        if not c["null_unit"] and c["type"] == 2:
            c["type"] = 1
        return model(c)
    raise ValueError(name)


MUTATIONS = {
    "player_0": "player answers 0 instead of 1",
    "no_minus": "Height2 byte returned without subtracting 1",
    "type_2_monster": "type 2 treated as a monster",
}

FIXED_CASES = [
    {"null_unit": True, "type": 0, "cls": 3, "null_row": False, "height2": 4},
    {"null_unit": False, "type": 0, "cls": 3, "null_row": False, "height2": 4},
    {"null_unit": False, "type": 1, "cls": 3, "null_row": False, "height2": 4},
    {"null_unit": False, "type": 1, "cls": 7, "null_row": True, "height2": 4},
    {"null_unit": False, "type": 1, "cls": 7, "null_row": False, "height2": 0},
    {"null_unit": False, "type": 2, "cls": 7, "null_row": False, "height2": 9},
    {"null_unit": False, "type": 5, "cls": 7, "null_row": False, "height2": 9},
]


def make_case(rng):
    return {"null_unit": rng.random() < 0.15, "type": rng.choice([0, 1, 1, 2, 3]), "cls": rng.randrange(0, 50),
            "null_row": rng.random() < 0.2, "height2": rng.randrange(0, 256)}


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
            if not any(mutated_predict(mname, c) != a for c, a in zip(cases, results, strict=True)):
                fails.append(f"mutant escaped: {mname} ({desc})")

    if fails:
        for line in fails:
            print("FAIL:", line)
        raise SystemExit(1)
    print(f"PASS: {NAME} ({len(cases)} cases, {len(MUTATIONS)} mutants)")


if __name__ == "__main__":
    main()
