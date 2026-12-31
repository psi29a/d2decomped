# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_005132c0 (ddraw_tile_draw) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python ddraw_tile_draw.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_005132c0

FUN_005132c0 (0x005132c0..0x00513324, 101 bytes) is the DirectDraw driver's
tile draw: fastcall with the tile in ECX and a second value in EDX, plus
seven stack words (ret 0x1c). It asks FUN_005fdea0(tile, 1, 0) to read the
tile's blocks and returns when that answers 0. Otherwise x = [ebp+8] - 0x50;
when [ebp+0x1c] is 1, x moves by -(DAT_007c9138 / 4), when it is 2 by
+(DAT_007c9138 / 4) (signed, toward zero). Then the callback at +0xc of the
table DAT_007c914c is called with ECX = tile, EDX = x, and the stack words
[ebp+0xc] (y) and EDX.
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
SEED = 639
NAME = "ddraw_tile_draw"

FUNC = 0x005132C0
TILE_BLOCKS = 0x005FDEA0
CALLBACK = 0x00513380
DRIVER_TABLE = 0x007C914C
BUFFER_WIDTH = 0x007C9138


def s32(value):
    value &= 0xFFFFFFFF
    return value - 0x100000000 if value >= 0x80000000 else value


class Rig:
    def __init__(self, machine):
        self.machine = machine
        self.case = None
        self.calls = []
        self.tile = 0
        self.table = machine.alloc(0x20)
        machine.hook(TILE_BLOCKS, self._blocks, 3)
        machine.hook(CALLBACK, self._draw, 2)

    def _blocks(self, engine):
        self.calls.append(("blocks", engine.arg(0) == self.tile, engine.arg(1), engine.arg(2)))
        return self.case["ready"]

    def _draw(self, engine):
        self.calls.append(("draw", engine.mu.reg_read(UC_X86_REG_ECX) == self.tile,
                           s32(engine.mu.reg_read(UC_X86_REG_EDX)), s32(engine.arg(0)), engine.arg(1)))
        return 0x55


RIG = None


def setup(machine):
    global RIG
    RIG = Rig(machine)
    machine.w32(DRIVER_TABLE, RIG.table)
    machine.w32(RIG.table + 0xC, CALLBACK)


def run_case(machine, case):
    rig = RIG
    rig.case = case
    rig.calls = []
    rig.tile = machine.alloc(0x60)
    machine.w32(BUFFER_WIDTH, case["width"])
    answer = machine.call(FUNC, case["x"], case["y"], 0x1111, 0x2222, 0x3333, case["shift"], 0x4444,
                          ecx=rig.tile, edx=case["edx"], limit=LIMIT, require_return=True)
    return answer, rig.calls


def div4(value):
    value = s32(value)
    return -((-value) // 4) if value < 0 else value // 4


def model(case, bias=0x50, left=1, right=2, divisor=4):
    calls = [("blocks", True, 1, 0)]
    if case["ready"] == 0:
        return 0, calls
    pos = s32(case["x"] - bias)
    quarter = div4(case["width"]) if divisor == 4 else s32(case["width"]) // divisor
    if case["shift"] == left:
        pos = s32(pos - quarter)
    elif case["shift"] == right:
        pos = s32(pos + quarter)
    calls.append(("draw", True, pos, s32(case["y"]), case["edx"]))
    return 0x55, calls


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "no_bias":
        return model(case, bias=0)
    if name == "shift_swapped":
        return model(case, left=2, right=1)
    if name == "half_width":
        return model(case, divisor=2)
    if name == "ignore_ready":
        altered = dict(case)
        altered["ready"] = 1
        return model(altered)
    raise ValueError(name)


MUTATIONS = {
    "no_bias": "0x50 not subtracted from x",
    "shift_swapped": "panel shifts 1 and 2 exchanged",
    "half_width": "shift of half the width instead of a quarter",
    "ignore_ready": "callback called even when the tile blocks are not read",
}

FIXED_CASES = [
    {"ready": 0, "x": 300, "y": 200, "shift": 0, "width": 800, "edx": 0x1234},
    {"ready": 1, "x": 300, "y": 200, "shift": 0, "width": 800, "edx": 0x1234},
    {"ready": 1, "x": 300, "y": 200, "shift": 1, "width": 800, "edx": 0x1234},
    {"ready": 1, "x": 300, "y": 200, "shift": 2, "width": 800, "edx": 0xABCD},
    {"ready": 1, "x": 300, "y": 200, "shift": 3, "width": 800, "edx": 0x1234},
    {"ready": 1, "x": 300, "y": 200, "shift": 1, "width": 0xFFFFFD83, "edx": 5},
    {"ready": 1, "x": 300, "y": 200, "shift": 2, "width": 0xFFFFFFFD, "edx": 5},
    {"ready": 1, "x": 10, "y": 0xFFFFFFFF, "shift": 0, "width": 640, "edx": 0},
]


def make_case(rng):
    return {"ready": rng.choice([0, 1, 1, 1]), "x": rng.randrange(0, 2000), "y": rng.randrange(0, 1000),
            "shift": rng.choice([0, 1, 2, 3, 7]), "width": rng.choice([640, 800, 1024, 0xFFFFFD80]),
            "edx": rng.randrange(0, 0x10000)}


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
