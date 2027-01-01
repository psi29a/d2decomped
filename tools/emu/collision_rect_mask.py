# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0064cc30 (collision_rect_mask) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python collision_rect_mask.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_0064cc30

FUN_0064cc30 (0x0064cc30..0x0064ccd1, 161 bytes) ors the collision bits
inside a rectangle. EAX is the grid, EDX the rectangle, and one stack
word is the mask (ret 4). The grid holds origin x at +0, origin y at +4,
width at +8 and the word cells at +0x20. The rectangle holds x0, y0, x1
and y1 at +0, +4, +8 and +0xc. Coordinates are made relative to the
origin. When relative y0 is above relative y1, no cell is read. Otherwise
each row from relative y0 through relative y1 is visited, and a row reads
cells from relative x0 through relative x1 only when relative x0 is not
above relative x1. Each visited cell is masked and ored into the low
word of the result. The high word of the result is the high word of the
rectangle's y1. It returns that EAX. No callee.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
LIMIT = 20000
SEED = 765
NAME = "collision_rect_mask"

FUNC = 0x0064CC30
W = 8
H = 8


class Rig:
    def __init__(self, machine):
        self.machine = machine
        self.grid = machine.alloc(0x40)
        self.cells = machine.alloc(W * H * 2 + 16)
        self.rect = machine.alloc(0x10)


RIG = None


def setup(machine):
    global RIG
    RIG = Rig(machine)


def put32(machine, addr, value):
    machine.mu.mem_write(addr, (value & 0xFFFFFFFF).to_bytes(4, "little"))


def run_case(machine, case):
    rig = RIG
    snap = {
        "ox": case["ox"], "oy": case["oy"],
        "x0": case["x0"], "y0": case["y0"], "x1": case["x1"], "y1": case["y1"],
        "mask": case["mask"], "cells": list(case["cells"]),
    }
    put32(machine, rig.grid + 0, snap["ox"])
    put32(machine, rig.grid + 4, snap["oy"])
    put32(machine, rig.grid + 8, W)
    put32(machine, rig.grid + 0x20, rig.cells)
    blob = b"".join((v & 0xFFFF).to_bytes(2, "little") for v in snap["cells"])
    machine.mu.mem_write(rig.cells, blob)
    put32(machine, rig.rect + 0, snap["x0"])
    put32(machine, rig.rect + 4, snap["y0"])
    put32(machine, rig.rect + 8, snap["x1"])
    put32(machine, rig.rect + 0xC, snap["y1"])
    return machine.call(FUNC, snap["mask"], regs={"eax": rig.grid}, edx=rig.rect,
                        limit=LIMIT, require_return=True)


def signed(v):
    v &= 0xFFFFFFFF
    return v - (1 << 32) if v >= 1 << 31 else v


def model(case, use_mask=True, skip_x=True, y_inclusive=True):
    ox, oy = signed(case["ox"]), signed(case["oy"])
    x0 = signed(case["x0"]) - ox
    y0 = signed(case["y0"]) - oy
    x1 = signed(case["x1"]) - ox
    y1 = signed(case["y1"]) - oy
    acc = 0
    if y0 <= y1:
        last = y1 if y_inclusive else y1 - 1
        for y in range(y0, last + 1):
            if x0 <= x1:
                xs = range(x0, x1 + 1)
            elif not skip_x:
                xs = range(x1, x0 + 1)
            else:
                xs = range(0)
            for x in xs:
                    cell = case["cells"][y * W + x]
                    acc |= (cell & case["mask"]) if use_mask else cell
                    acc &= 0xFFFF
    high = case["y1"] & 0xFFFF0000
    return (high | acc) & 0xFFFFFFFF


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "mask_ignored":
        return model(case, use_mask=False)
    if name == "x_order_ignored":
        return model(case, skip_x=False)
    if name == "y_exclusive":
        return model(case, y_inclusive=False)
    if name == "always_zero":
        return case["y1"] & 0xFFFF0000
    raise ValueError(name)


MUTATIONS = {
    "mask_ignored": "cells ored without the mask",
    "x_order_ignored": "rows read even when relative x0 is above relative x1",
    "y_exclusive": "last row relative y1 not visited",
    "always_zero": "low word always 0",
}


def case(x0, y0, x1, y1, mask, cells, ox=0, oy=0):
    return {"ox": ox, "oy": oy, "x0": x0, "y0": y0, "x1": x1, "y1": y1, "mask": mask, "cells": cells}


def grid_cells(seed=1):
    return [((i * 37 + seed * 11) ^ (i << 3)) & 0xFFFF for i in range(W * H)]


CELLS = grid_cells()

FIXED_CASES = [
    case(1, 1, 3, 3, 0xFFFF, CELLS),
    case(1, 1, 3, 3, 0x000F, CELLS),
    case(2, 2, 2, 2, 0xFFFF, CELLS),
    case(3, 1, 1, 3, 0xFFFF, CELLS),
    case(1, 3, 3, 1, 0xFFFF, CELLS),
    case(0, 0, 0, 0, 0xFFFF, CELLS),
    case(2, 2, 4, 4, 0x00FF, CELLS, ox=1, oy=1),
    case(1, 1, 2, 2, 0xFFFF, CELLS),
    case(0, 0, 7, 7, 0xFFFF, CELLS),
    case(4, 0, 4, 7, 0xF0F0, CELLS),
]


def make_case(rng):
    ox = rng.randrange(0, 2)
    oy = rng.randrange(0, 2)
    x0 = rng.randrange(0, 6) + ox
    x1 = rng.randrange(0, 6) + ox
    y0 = rng.randrange(0, 6) + oy
    y1 = rng.randrange(0, 6) + oy
    if rng.randrange(0, 5) == 0:
        y1 = y1
    return case(x0, y0, x1, y1, rng.choice([0xFFFF, 0x00FF, 0x0F0F, 0x0001, 0]),
                grid_cells(rng.randrange(1, 9)), ox, oy)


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
