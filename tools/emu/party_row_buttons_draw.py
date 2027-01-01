# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00499f40 (party_row_buttons_draw) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python party_row_buttons_draw.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_00499f40

FUN_00499f40 (0x00499f40..0x00499fbf, 128 bytes) takes the row y in EAX
and no stack word (plain RET). It zeroes a 0x48-byte cel context on the
stack, puts the party button cel DAT_007bf028 at its +0x34, draws frame 0
through FUN_004f6480 at panel x 0x7a2858 + 0xc, y EAX - panel y 0x7a285c,
then frame 1 at panel x + 0x10b, same y. Both draws pass -1, 5 and 0.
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
SEED = 697
NAME = "party_row_buttons_draw"

FUNC = 0x00499F40
CEL_DRAW = 0x004F6480
BUTTON_CEL = 0x007BF028
PANEL_X = 0x007A2858
PANEL_Y = 0x007A285C


def frame_pointer(engine, value):
    offset = value - engine.mu.reg_read(UC_X86_REG_EBP)
    labels = {
        -0x48: "frame-0x48",
    }
    return labels.get(offset, value)


class Rig:
    def __init__(self, machine):
        self.machine = machine
        self.draws = []
        machine.hook(CEL_DRAW, self._draw, 6)

    def _draw(self, engine):
        cel = engine.arg(0)
        frame = self.machine.r32(cel)
        ptr = self.machine.r32(cel + 0x34)
        rest = bytes(self.machine.read(cel + 4, 0x30)) + bytes(self.machine.read(cel + 0x38, 0x10))
        self.draws.append((frame, ptr, rest, engine.arg(1),
                           engine.arg(2), engine.arg(3), engine.arg(4), engine.arg(5),
                           frame_pointer(engine, cel)))
        return 0


RIG = None
def setup(machine):
    global RIG
    RIG = Rig(machine)


def run_case(machine, case):
    rig = RIG
    rig.draws = []
    machine.w32(BUTTON_CEL, case["cel"])
    machine.w32(PANEL_X, case["px"])
    machine.w32(PANEL_Y, case["py"])
    machine.call(FUNC, limit=LIMIT, require_return=True, regs={"eax": case["y"]})
    return rig.draws


def model(case, left=0xC, right=0x10B, second=1):
    y = (case["y"] - case["py"]) & 0xFFFFFFFF
    x0 = (case["px"] + left) & 0xFFFFFFFF
    x1 = (case["px"] + right) & 0xFFFFFFFF
    rest = bytes(0x40)
    return [(0, case["cel"], rest, x0, y, 0xFFFFFFFF, 5, 0, "frame-0x48"),
            (second, case["cel"], rest, x1, y, 0xFFFFFFFF, 5, 0, "frame-0x48")]


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "left_is_0x10":
        return model(case, left=0x10)
    if name == "right_is_0x10c":
        return model(case, right=0x10C)
    if name == "second_frame_2":
        return model(case, second=2)
    if name == "y_adds_panel":
        alt = dict(case, py=-case["py"])
        return model(alt)
    raise ValueError(name)


MUTATIONS = {
    "left_is_0x10": "first button at panel x + 0x10",
    "right_is_0x10c": "second button at panel x + 0x10c",
    "second_frame_2": "second button drawn as frame 2",
    "y_adds_panel": "panel y added instead of subtracted",
}

FIXED_CASES = [
    {"y": 100, "px": 0, "py": 0, "cel": 0x12340000},
    {"y": 0x1E0, "px": 0x50, "py": 0x1A0, "cel": 0x0BADF00D},
    {"y": 10, "px": 0xFFFFFFF0, "py": 20, "cel": 0},
    {"y": 0, "px": 0x7FFFFFFF, "py": 0xFFFFFFFF, "cel": 0x7BF02800},
]


def make_case(rng):
    return {"y": rng.randrange(0, 0x400), "px": rng.choice([0, 0x50, rng.randrange(0, 1 << 32)]),
            "py": rng.randrange(0, 0x400), "cel": rng.randrange(0, 1 << 32)}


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
