# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0049a3d0 (party_column_text) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python party_column_text.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_0049a3d0

FUN_0049a3d0 (0x0049a3d0..0x0049a436, 103 bytes) takes the column in ECX,
the baseline in EAX and one stack word (ret 4). A column above 6 (unsigned)
draws nothing. Columns 0..6 pick the string ids 0x103a, 0x103b, 0x103d,
0x103e, 0x103c, 0x2771 and 0x2772 through the table at 0x49a438. The string
FUN_00524a30(id) is drawn by FUN_00502320 at x = DAT_007a2858 + 0x24,
y = EAX - DAT_007a285c, with the stack word as colour and flag 0.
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
SEED = 647
NAME = "party_column_text"

FUNC = 0x0049A3D0
STRING_LOOKUP = 0x00524A30
TEXT_DRAW = 0x00502320
PANEL_X = 0x007A2858
PANEL_Y = 0x007A285C
STRING_IDS = [0x103A, 0x103B, 0x103D, 0x103E, 0x103C, 0x2771, 0x2772]


def s32(value):
    value &= 0xFFFFFFFF
    return value - 0x100000000 if value >= 0x80000000 else value


class Rig:
    def __init__(self, machine):
        self.machine = machine
        self.calls = []
        self.text = machine.alloc(0x20)
        machine.hook(STRING_LOOKUP, self._lookup, 0)
        machine.hook(TEXT_DRAW, self._draw, 3)

    def _lookup(self, engine):
        self.calls.append(("lookup", engine.mu.reg_read(UC_X86_REG_ECX)))
        return self.text

    def _draw(self, engine):
        self.calls.append(("draw", engine.mu.reg_read(UC_X86_REG_ECX) == self.text,
                           s32(engine.mu.reg_read(UC_X86_REG_EDX)), s32(engine.arg(0)), engine.arg(1), engine.arg(2)))
        return 0


RIG = None


def setup(machine):
    global RIG
    RIG = Rig(machine)


def run_case(machine, case):
    rig = RIG
    rig.calls = []
    machine.w32(PANEL_X, case["px"])
    machine.w32(PANEL_Y, case["py"])
    machine.call(FUNC, case["colour"], ecx=case["column"], limit=LIMIT, require_return=True,
                 regs={"eax": case["y"]})
    return rig.calls


def model(case, ids=None, x_off=0x24):
    ids = STRING_IDS if ids is None else ids
    column = case["column"] & 0xFFFFFFFF
    if column > 6:
        return []
    return [("lookup", ids[column]),
            ("draw", True, s32(case["px"] + x_off), s32(case["y"] - case["py"]), case["colour"], 0)]


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "ids_in_order":
        return model(case, ids=[0x103A, 0x103B, 0x103C, 0x103D, 0x103E, 0x2771, 0x2772])
    if name == "x_off_20":
        return model(case, x_off=0x20)
    if name == "column_7_draws":
        if (case["column"] & 0xFFFFFFFF) == 7:
            altered = dict(case)
            altered["column"] = 6
            return model(altered)
        return model(case)
    if name == "y_plus_panel":
        calls = model(case)
        if calls:
            draw = calls[1]
            calls[1] = (draw[0], draw[1], draw[2], s32(case["y"] + case["py"]), draw[4], draw[5])
        return calls
    raise ValueError(name)


MUTATIONS = {
    "ids_in_order": "string ids 0x103c..0x103e taken in numeric order",
    "x_off_20": "text drawn at panel x + 0x20",
    "column_7_draws": "column 7 draws the last string",
    "y_plus_panel": "panel y added instead of subtracted",
}

FIXED_CASES = [
    {"column": 0, "y": 100, "px": 10, "py": 5, "colour": 1},
    {"column": 1, "y": 100, "px": 10, "py": 5, "colour": 1},
    {"column": 2, "y": 100, "px": 10, "py": 5, "colour": 2},
    {"column": 3, "y": 100, "px": 10, "py": 5, "colour": 3},
    {"column": 4, "y": 100, "px": 10, "py": 5, "colour": 4},
    {"column": 5, "y": 100, "px": 10, "py": 5, "colour": 0},
    {"column": 6, "y": 100, "px": 10, "py": 5, "colour": 0},
    {"column": 7, "y": 100, "px": 10, "py": 5, "colour": 0},
    {"column": 0xFFFFFFFF, "y": 100, "px": 10, "py": 5, "colour": 0},
    {"column": 3, "y": 3, "px": 0, "py": 9, "colour": 8},
]


def make_case(rng):
    return {"column": rng.choice([0, 1, 2, 3, 4, 5, 6, 7, 8, 100]), "y": rng.randrange(0, 600),
            "px": rng.randrange(-50, 300) & 0xFFFFFFFF, "py": rng.randrange(-50, 300) & 0xFFFFFFFF,
            "colour": rng.randrange(0, 16)}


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
