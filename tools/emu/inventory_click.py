# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_004922a0 (inventory_click) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python inventory_click.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_004922a0

FUN_004922a0 (0x004922a0..0x0049230b, 108 bytes) takes one stack word, a
message record (ret 4). It stores the record's x word (+0xc) in
DAT_007bca4c and its y word (+0xe) in DAT_007bcbd8, sets record +0x18 to 1
and +0x1c to 0, and calls FUN_00420290(record). It answers 1 after calling
FUN_004912a0(record) when x is in [DAT_007bcaa0, DAT_007bcaa4) and y is in
[DAT_007bcaa8, DAT_007bcaac] (signed compares); otherwise it answers 0.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
LIMIT = 2000
SEED = 656
NAME = "inventory_click"

FUNC = 0x004922A0
NOTIFY = 0x00420290
INV_CLICK = 0x004912A0
MOUSE_X = 0x007BCA4C
MOUSE_Y = 0x007BCBD8
LEFT = 0x007BCAA0
RIGHT = 0x007BCAA4
TOP = 0x007BCAA8
BOTTOM = 0x007BCAAC


def s32(value):
    value &= 0xFFFFFFFF
    return value - 0x100000000 if value >= 0x80000000 else value


class Rig:
    def __init__(self, machine):
        self.machine = machine
        self.calls = []
        self.record = 0
        machine.hook(NOTIFY, self._notify, 1)
        machine.hook(INV_CLICK, self._click, 1)

    def _notify(self, engine):
        record = self.record
        self.calls.append(("notify", engine.arg(0) == record, self.machine.r32(record + 0x18),
                           self.machine.r32(record + 0x1C), self.machine.r32(MOUSE_X), self.machine.r32(MOUSE_Y)))
        return 0

    def _click(self, engine):
        self.calls.append(("click", engine.arg(0) == self.record))
        return 0


RIG = None


def setup(machine):
    global RIG
    RIG = Rig(machine)


def run_case(machine, case):
    rig = RIG
    rig.calls = []
    rig.record = machine.alloc(0x20)
    machine.mu.mem_write(rig.record + 0xC, (case["x"] & 0xFFFF).to_bytes(2, "little"))
    machine.mu.mem_write(rig.record + 0xE, (case["y"] & 0xFFFF).to_bytes(2, "little"))
    machine.w32(rig.record + 0x18, 0x55)
    machine.w32(rig.record + 0x1C, 0x66)
    machine.w32(LEFT, case["left"])
    machine.w32(RIGHT, case["right"])
    machine.w32(TOP, case["top"])
    machine.w32(BOTTOM, case["bottom"])
    answer = machine.call(FUNC, rig.record, limit=LIMIT, require_return=True)
    return (answer, machine.r32(MOUSE_X), machine.r32(MOUSE_Y), machine.r32(rig.record + 0x18),
            machine.r32(rig.record + 0x1C), rig.calls)


def model(case, right_open=True, bottom_closed=True):
    pos_x = case["x"] & 0xFFFF
    pos_y = case["y"] & 0xFFFF
    calls = [("notify", True, 1, 0, pos_x, pos_y)]
    inside_x = s32(case["left"]) <= pos_x and (pos_x < s32(case["right"]) if right_open else pos_x <= s32(case["right"]))
    inside_y = s32(case["top"]) <= pos_y and (pos_y <= s32(case["bottom"]) if bottom_closed else pos_y < s32(case["bottom"]))
    if inside_x and inside_y:
        calls.append(("click", True))
        return 1, pos_x, pos_y, 1, 0, calls
    return 0, pos_x, pos_y, 1, 0, calls


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "right_closed":
        return model(case, right_open=False)
    if name == "bottom_open":
        return model(case, bottom_closed=False)
    if name == "left_exclusive":
        pos_x = case["x"] & 0xFFFF
        if pos_x == s32(case["left"]):
            altered = dict(case)
            altered["left"] = (case["left"] + 1) & 0xFFFFFFFF
            return model(altered)
        return model(case)
    if name == "answer_inverted":
        result = list(model(case))
        result[0] = 1 - result[0]
        return tuple(result)
    raise ValueError(name)


MUTATIONS = {
    "right_closed": "right edge included",
    "bottom_open": "bottom edge excluded",
    "left_exclusive": "left edge excluded",
    "answer_inverted": "answers 0 inside and 1 outside",
}

FIXED_CASES = [
    {"x": 100, "y": 200, "left": 100, "right": 300, "top": 200, "bottom": 400},
    {"x": 300, "y": 200, "left": 100, "right": 300, "top": 200, "bottom": 400},
    {"x": 299, "y": 400, "left": 100, "right": 300, "top": 200, "bottom": 400},
    {"x": 299, "y": 401, "left": 100, "right": 300, "top": 200, "bottom": 400},
    {"x": 99, "y": 300, "left": 100, "right": 300, "top": 200, "bottom": 400},
    {"x": 150, "y": 199, "left": 100, "right": 300, "top": 200, "bottom": 400},
    {"x": 150, "y": 300, "left": 0xFFFFFFF0, "right": 300, "top": 0xFFFFFFF0, "bottom": 400},
    {"x": 0xFFFF, "y": 300, "left": 100, "right": 300, "top": 200, "bottom": 400},
]


def make_case(rng):
    left = rng.randrange(50, 200)
    top = rng.randrange(50, 200)
    right = left + rng.randrange(20, 200)
    bottom = top + rng.randrange(20, 200)
    return {"x": rng.choice([left - 1, left, right - 1, right, rng.randrange(left - 5, right + 5)]),
            "y": rng.choice([top - 1, top, bottom, bottom + 1, rng.randrange(top - 5, bottom + 5)]),
            "left": left, "right": right, "top": top, "bottom": bottom}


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
