# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0049d9a0 (chat_box_panel_clip) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python chat_box_panel_clip.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_0049d9a0

FUN_0049d9a0 (0x0049d9a0..0x0049da09, 106 bytes) takes the box in ESI and
the point (left, top) in EDI, and answers 1. A box state (+0x16) of 0
becomes 1; a state of 3 returns at once. Otherwise the panel state
FUN_0045ae90 decides: 3 (both sides) draws nothing; 1 (right side) draws
nothing when left > DAT_0071146c / 2 - 10; 2 (left side) draws nothing when
left < DAT_0071146c / 2 + 10 (halves truncated toward zero). In every other
case FUN_0049d8e0(box, left, top) draws the box.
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
SEED = 652
NAME = "chat_box_panel_clip"

FUNC = 0x0049D9A0
BOX_DRAW = 0x0049D8E0
PANEL_STATE = 0x007A5210
SCREEN_WIDTH = 0x0071146C


def s32(value):
    value &= 0xFFFFFFFF
    return value - 0x100000000 if value >= 0x80000000 else value


class Rig:
    def __init__(self, machine):
        self.calls = []
        self.box = 0
        machine.hook(BOX_DRAW, self._draw, 1)

    def _draw(self, engine):
        self.calls.append(("draw", engine.mu.reg_read(UC_X86_REG_ECX) == self.box,
                           s32(engine.mu.reg_read(UC_X86_REG_EDX)), s32(engine.arg(0))))
        return 0


RIG = None


def setup(machine):
    global RIG
    RIG = Rig(machine)


def run_case(machine, case):
    rig = RIG
    rig.calls = []
    rig.box = machine.alloc(0x20)
    point = machine.alloc(8)
    machine.w32(rig.box + 0x16, case["state"])
    machine.w32(point, case["left"])
    machine.w32(point + 4, case["top"])
    machine.w32(PANEL_STATE, case["panel"])
    machine.w32(SCREEN_WIDTH, case["width"])
    answer = machine.call(FUNC, limit=LIMIT, require_return=True, regs={"esi": rig.box, "edi": point})
    return answer, machine.r32(rig.box + 0x16), rig.calls


def half(width):
    width = s32(width)
    return -((-width) // 2) if width < 0 else width // 2


def model(case, margin=10, right_strict=True):
    state = case["state"]
    calls = []
    if state == 3:
        return 1, state, calls
    if state == 0:
        state = 1
    panel = case["panel"]
    left = s32(case["left"])
    middle = half(case["width"])
    draw = True
    if panel == 3:
        draw = False
    elif panel == 1:
        draw = not (left > middle - margin if right_strict else left >= middle - margin)
    elif panel == 2:
        draw = left >= middle + margin
    if draw:
        calls.append(("draw", True, left, s32(case["top"])))
    return 1, state, calls


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "margin_8":
        return model(case, margin=8)
    if name == "right_inclusive":
        return model(case, right_strict=False)
    if name == "state3_drawn":
        altered = dict(case)
        if case["state"] == 3:
            altered["state"] = 2
        return model(altered)
    if name == "state0_kept":
        answer, state, calls = model(case)
        if case["state"] == 0:
            state = 0
        return answer, state, calls
    raise ValueError(name)


MUTATIONS = {
    "margin_8": "margin of 8 instead of 10",
    "right_inclusive": "right panel drops a box whose left is exactly W/2 - 10",
    "state3_drawn": "box state 3 not returned early",
    "state0_kept": "box state 0 not changed to 1",
}

FIXED_CASES = [
    {"state": 3, "panel": 0, "left": 0, "top": 5, "width": 800},
    {"state": 0, "panel": 0, "left": 10, "top": 5, "width": 800},
    {"state": 1, "panel": 1, "left": 390, "top": 5, "width": 800},
    {"state": 1, "panel": 1, "left": 391, "top": 5, "width": 800},
    {"state": 1, "panel": 2, "left": 410, "top": 5, "width": 800},
    {"state": 1, "panel": 2, "left": 409, "top": 5, "width": 800},
    {"state": 2, "panel": 3, "left": 0, "top": 5, "width": 800},
    {"state": 2, "panel": 1, "left": 389, "top": 7, "width": 799},
    {"state": 2, "panel": 2, "left": 409, "top": 7, "width": 799},
    {"state": 1, "panel": 4, "left": 700, "top": 7, "width": 800},
]


def make_case(rng):
    width = rng.choice([640, 800, 799])
    middle = width // 2
    return {"state": rng.choice([0, 1, 2, 3, 4]), "panel": rng.choice([0, 1, 2, 3]),
            "left": rng.choice([middle - 11, middle - 10, middle - 9, middle + 9, middle + 10, middle + 11,
                                 rng.randrange(0, width)]) & 0xFFFFFFFF,
            "top": rng.randrange(0, 500), "width": width}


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
