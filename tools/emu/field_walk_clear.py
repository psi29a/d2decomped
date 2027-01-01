# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0066a670 (field_walk_clear) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python field_walk_clear.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_0066a670

FUN_0066a670 (0x0066a670..0x0066a6f7, 136 bytes) takes five stack words
(RET 0x14): a field, a room, x, y and a mask. A null room answers 0.
FUN_0064cb30(room, x, y, mask) non-zero (low 16 bits) answers 1. Else it
walks the field back with FUN_0066a5d0(field, &x, &y) and tests each step
with FUN_0064cb30 until a step answers non-zero (answer 1) or the walk
answers 0 (answer 0).
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_EBP

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
LIMIT = 20000
SEED = 714
NAME = "field_walk_clear"

FUNC = 0x0066A670
POINT_TEST = 0x0064CB30
FIELD_STEP = 0x0066A5D0


def frame_pointer(engine, value):
    offset = value - engine.mu.reg_read(UC_X86_REG_EBP)
    labels = {
        0x10: "frame+0x10",
        0x14: "frame+0x14",
    }
    return labels.get(offset, value)


class Rig:
    def __init__(self, machine):
        self.machine = machine
        self.case = None
        self.calls = []
        self.steps = 0
        self.field = machine.alloc(0x20)
        self.room = machine.alloc(0x20)
        machine.hook(POINT_TEST, self._test, 4)
        machine.hook(FIELD_STEP, self._step, 3)

    def _test(self, engine):
        self.calls.append(("test", engine.arg(0) == self.room, engine.arg(1), engine.arg(2), engine.arg(3)))
        hits = self.case["hits"]
        index = len([c for c in self.calls if c[0] == "test"]) - 1
        return hits[index] if index < len(hits) else 0

    def _step(self, engine):
        x = self.machine.r32(engine.arg(1))
        y = self.machine.r32(engine.arg(2))
        self.calls.append(("step", engine.arg(0) == self.field, x, y,
                           frame_pointer(engine, engine.arg(1)),
                           frame_pointer(engine, engine.arg(2))))
        index = self.steps
        self.steps += 1
        if index >= len(self.case["walk"]):
            return 0
        nx, ny = self.case["walk"][index]
        self.machine.w32(engine.arg(1), nx)
        self.machine.w32(engine.arg(2), ny)
        return 1


RIG = None


def setup(machine):
    global RIG
    RIG = Rig(machine)


def run_case(machine, case):
    rig = RIG
    rig.case = case
    rig.calls = []
    rig.steps = 0
    room = 0 if case["room_null"] else rig.room
    answer = machine.call(FUNC, rig.field, room, case["x"], case["y"], case["mask"],
                          limit=LIMIT, require_return=True)
    return answer, rig.calls


def model(case, first_hits=True):
    if case["room_null"]:
        return 0, []
    calls = [("test", True, case["x"], case["y"], case["mask"])]
    hits = case["hits"]
    if first_hits and hits and hits[0] & 0xFFFF:
        return 1, calls
    x, y = case["x"], case["y"]
    step = 0
    tested = 1
    while True:
        calls.append(("step", True, x, y, "frame+0x10", "frame+0x14"))
        if step >= len(case["walk"]):
            return 0, calls
        x, y = case["walk"][step]
        step += 1
        calls.append(("test", True, x, y, case["mask"]))
        value = hits[tested] if tested < len(hits) else 0
        tested += 1
        if value & 0xFFFF:
            return 1, calls


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "first_test_skipped":
        return model(case, first_hits=False)
    if name == "null_room_walks":
        if case["room_null"]:
            return model(dict(case, room_null=False))
        return model(case)
    if name == "hit_inverted":
        answer, calls = model(case)
        if not case["room_null"]:
            return 1 - answer, calls
        return answer, calls
    if name == "high_bits_count":
        alt = dict(case, hits=[1 if h else 0 for h in case["hits"]])
        return model(alt)
    raise ValueError(name)


MUTATIONS = {
    "first_test_skipped": "first point hit ignored",
    "null_room_walks": "null room still tested",
    "hit_inverted": "hit answer inverted",
    "high_bits_count": "high bits of the test answer count as a hit",
}

BASE = {"room_null": False, "x": 5, "y": 6, "mask": 0xC01, "hits": [0], "walk": []}

FIXED_CASES = [
    dict(BASE, room_null=True),
    dict(BASE, hits=[1]),
    dict(BASE, hits=[0x10000]),
    dict(BASE),
    dict(BASE, walk=[[7, 8], [9, 10]], hits=[0, 0, 1]),
    dict(BASE, walk=[[7, 8], [9, 10]], hits=[0, 0, 0]),
    dict(BASE, walk=[[7, 8]], hits=[0, 0x10001]),
]


def make_case(rng):
    n = rng.randrange(0, 4)
    walk = [[rng.randrange(0, 50), rng.randrange(0, 50)] for _ in range(n)]
    hits = [rng.choice([0, 0, 0, 1, 0x10000]) for _ in range(n + 1)]
    return {"room_null": rng.random() < 0.1, "x": rng.randrange(0, 50), "y": rng.randrange(0, 50),
            "mask": rng.choice([0xC01, 0x1C09]), "hits": hits, "walk": walk}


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
