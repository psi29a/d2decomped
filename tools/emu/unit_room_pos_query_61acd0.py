# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00460de0 (unit_room_pos_query_61acd0) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python unit_room_pos_query_61acd0.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_00460de0

FUN_00460de0 (0x00460de0..0x00460e60, 129 bytes) takes the unit in ESI and
no stack word (plain RET). For unit types 2, 4 and 5 the position is the
static path's +0xc / +0x10. Otherwise it is FUN_006488c0(path) and
FUN_00648900(path), or 0 and 0 when the path +0x2c is null. It answers
FUN_0061acd0(FUN_00620bb0(unit), x, y, FUN_00620f50(unit)).
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
LIMIT = 20000
SEED = 699
NAME = "unit_room_pos_query_61acd0"

FUNC = 0x00460DE0
PATH_X = 0x006488C0
PATH_Y = 0x00648900
UNIT_ROOM = 0x00620BB0
UNIT_SIZE = 0x00620F50
ROOM_QUERY = 0x0061ACD0


class Rig:
    def __init__(self, machine):
        self.machine = machine
        self.case = None
        self.calls = []
        self.unit = machine.alloc(0x40)
        self.path = machine.alloc(0x20)
        machine.hook(PATH_X, self._px, 1)
        machine.hook(PATH_Y, self._py, 1)
        machine.hook(UNIT_ROOM, self._room, 1)
        machine.hook(UNIT_SIZE, self._size, 1)
        machine.hook(ROOM_QUERY, self._query, 4)

    def _px(self, engine):
        self.calls.append(("px", engine.arg(0) == self.path))
        return self.case["px"]

    def _py(self, engine):
        self.calls.append(("py", engine.arg(0) == self.path))
        return self.case["py"]

    def _room(self, engine):
        self.calls.append(("room", engine.arg(0) == self.unit))
        return 0x6000

    def _size(self, engine):
        self.calls.append(("size", engine.arg(0) == self.unit))
        return 0x77

    def _query(self, engine):
        self.calls.append(("query", engine.arg(0), engine.arg(1), engine.arg(2), engine.arg(3)))
        return 0x4242


RIG = None


def setup(machine):
    global RIG
    RIG = Rig(machine)


def run_case(machine, case):
    rig = RIG
    rig.case = case
    rig.calls = []
    machine.w32(rig.unit, case["type"])
    machine.w32(rig.unit + 0x2C, 0 if case["null_path"] else rig.path)
    machine.w32(rig.path + 0xC, case["sx"])
    machine.w32(rig.path + 0x10, case["sy"])
    answer = machine.call(FUNC, limit=LIMIT, require_return=True, regs={"esi": rig.unit})
    return answer, rig.calls


def model(case, static_types=(2, 4, 5)):
    calls = []
    if case["type"] in static_types:
        x, y = case["sx"], case["sy"]
    else:
        if case["null_path"]:
            x = 0
        else:
            calls.append(("px", True))
            x = case["px"]
        if case["null_path"]:
            y = 0
        else:
            calls.append(("py", True))
            y = case["py"]
    calls.append(("room", True))
    calls.append(("size", True))
    calls.append(("query", 0x6000, x, y, 0x77))
    return 0x4242, calls


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "type_3_static":
        return model(case, static_types=(2, 3, 4, 5))
    if name == "type_4_dynamic":
        return model(case, static_types=(2, 5))
    if name == "null_path_reads":
        if case["type"] not in (2, 4, 5) and case["null_path"]:
            calls = [("room", True), ("size", True), ("query", 0x6000, case["sx"], case["sy"], 0x77)]
            return 0x4242, calls
        return model(case)
    if name == "swap_xy":
        answer, calls = model(case)
        last = calls[-1]
        calls[-1] = (last[0], last[1], last[3], last[2], last[4])
        return answer, calls
    raise ValueError(name)


MUTATIONS = {
    "type_3_static": "missile type 3 read as a static path",
    "type_4_dynamic": "object type 4 read through the path getters",
    "null_path_reads": "null dynamic path read instead of 0, 0",
    "swap_xy": "x and y swapped in the query",
}

FIXED_CASES = [
    {"type": 0, "null_path": False, "sx": 11, "sy": 12, "px": 21, "py": 22},
    {"type": 1, "null_path": True, "sx": 11, "sy": 12, "px": 21, "py": 22},
    {"type": 2, "null_path": False, "sx": 31, "sy": 32, "px": 21, "py": 22},
    {"type": 3, "null_path": False, "sx": 11, "sy": 12, "px": 41, "py": 42},
    {"type": 4, "null_path": False, "sx": 51, "sy": 52, "px": 21, "py": 22},
    {"type": 5, "null_path": False, "sx": 61, "sy": 62, "px": 21, "py": 22},
    {"type": 6, "null_path": False, "sx": 11, "sy": 12, "px": 71, "py": 72},
    {"type": 3, "null_path": True, "sx": 11, "sy": 12, "px": 41, "py": 42},
]


def make_case(rng):
    kind = rng.randrange(0, 7)
    return {"type": kind, "null_path": rng.random() < 0.3 and kind not in (2, 4, 5),
            "sx": rng.randrange(0, 1000), "sy": rng.randrange(0, 1000),
            "px": rng.randrange(0, 1000), "py": rng.randrange(0, 1000)}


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
