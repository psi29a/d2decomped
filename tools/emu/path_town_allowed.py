# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_006483a0 (path_town_allowed) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python path_town_allowed.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_006483a0

FUN_006483a0 (0x006483a0..0x00648426, 135 bytes) takes the unit in ECX
and the path in ESI, no stack word (plain RET). It answers 1 when the
unit is null, is not a monster (type != 1), or FUN_0063e860(unit) is
non-zero. Otherwise the room is the path's +0xc; when that is null it is
FUN_00463740 of the midpoint of the path's words +0 and +4 and of +2 and
+6 (room +8), then FUN_00463740 of that room at the words +4 and +6.
It answers 1 when FUN_0061ab00(room) is 0, else 0.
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
SEED = 713
NAME = "path_town_allowed"

FUNC = 0x006483A0
UNIT_EXEMPT = 0x0063E860
ROOM_AT = 0x00463740
ROOM_TOWN = 0x0061AB00


class Rig:
    def __init__(self, machine):
        self.machine = machine
        self.case = None
        self.calls = []
        self.unit = machine.alloc(0x40)
        self.path = machine.alloc(0x40)
        self.n = 0
        machine.hook(UNIT_EXEMPT, self._exempt, 0)
        machine.hook(ROOM_AT, self._at, 1)
        machine.hook(ROOM_TOWN, self._town, 1)

    def _exempt(self, engine):
        self.calls.append(("exempt", engine.mu.reg_read(UC_X86_REG_ECX) == self.unit))
        return self.case["exempt"]

    def _at(self, engine):
        self.n += 1
        self.calls.append(("at", engine.mu.reg_read(UC_X86_REG_ECX), engine.mu.reg_read(UC_X86_REG_EDX),
                           engine.arg(0)))
        return 0xA000 + self.n

    def _town(self, engine):
        self.calls.append(("town", engine.arg(0)))
        return self.case["town"]


RIG = None


def setup(machine):
    global RIG
    RIG = Rig(machine)


def run_case(machine, case):
    rig = RIG
    rig.case = case
    rig.calls = []
    rig.n = 0
    machine.w32(rig.unit, case["type"])
    for off, key in ((0, "x0"), (2, "y0"), (4, "x1"), (6, "y1")):
        machine.mu.mem_write(rig.path + off, case[key].to_bytes(2, "little"))
    machine.w32(rig.path + 8, 0xB000)
    machine.w32(rig.path + 0xC, 0 if case["room_null"] else 0xC000)
    ecx = 0 if case["unit_null"] else rig.unit
    answer = machine.call(FUNC, ecx=ecx, limit=LIMIT, require_return=True, regs={"esi": rig.path})
    return answer, rig.calls


def half(a, b):
    d = b - a
    q = int(d / 2)
    return (q + a) & 0xFFFFFFFF


def model(case, monster=1):
    if case["unit_null"] or case["type"] != monster:
        return 1, []
    calls = [("exempt", True)]
    if case["exempt"]:
        return 1, calls
    if case["room_null"]:
        mx = half(case["x0"], case["x1"])
        my = half(case["y0"], case["y1"])
        calls.append(("at", 0xB000, mx, my))
        calls.append(("at", 0xA001, case["x1"], case["y1"]))
        room = 0xA002
    else:
        room = 0xC000
    calls.append(("town", room))
    return (1 if case["town"] == 0 else 0), calls


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "type_0_monster":
        return model(case, monster=0)
    if name == "town_inverted":
        answer, calls = model(case)
        if calls and calls[-1][0] == "town":
            return 1 - answer, calls
        return answer, calls
    if name == "midpoint_is_start":
        answer, calls = model(case)
        calls = [list(c) for c in calls]
        for c in calls:
            if c[0] == "at" and c[1] == 0xB000:
                c[2] = case["x0"]
                c[3] = case["y0"]
        return answer, [tuple(c) for c in calls]
    if name == "exempt_inverted":
        if not case["unit_null"] and case["type"] == 1 and case["exempt"]:
            alt = dict(case, exempt=0)
            answer, calls = model(alt)
            return answer, calls
        if not case["unit_null"] and case["type"] == 1 and not case["exempt"]:
            return 1, [("exempt", True)]
        return model(case)
    raise ValueError(name)


MUTATIONS = {
    "type_0_monster": "player type 0 treated as a monster",
    "town_inverted": "town answer inverted",
    "midpoint_is_start": "midpoint replaced by the start point",
    "exempt_inverted": "FUN_0063e860 answer inverted",
}

BASE = {"unit_null": False, "type": 1, "exempt": 0, "room_null": False,
        "x0": 10, "y0": 20, "x1": 30, "y1": 50, "town": 0}

FIXED_CASES = [
    dict(BASE),
    dict(BASE, town=1),
    dict(BASE, unit_null=True),
    dict(BASE, type=0),
    dict(BASE, exempt=1),
    dict(BASE, room_null=True),
    dict(BASE, room_null=True, x0=11, y0=21, x1=30, y1=50, town=1),
    dict(BASE, room_null=True, x0=40, y0=60, x1=31, y1=51),
]


def make_case(rng):
    return {"unit_null": rng.random() < 0.1, "type": rng.choice([0, 1, 1, 1, 2]),
            "exempt": rng.choice([0, 0, 1]), "room_null": rng.random() < 0.5,
            "x0": rng.randrange(0, 200), "y0": rng.randrange(0, 200),
            "x1": rng.randrange(0, 200), "y1": rng.randrange(0, 200),
            "town": rng.choice([0, 1])}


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
