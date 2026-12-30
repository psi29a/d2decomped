# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_004df480 (lower_walls_draw) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python lower_walls_draw.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_004df480

FUN_004df480 (0x004df480..0x004df4ad, 46 bytes) takes the draw context in ECX
and returns nothing meaningful. It reads the grid side at context +0xeab0,
squares it, and walks that many 0x24-byte cells from the array at context
+0xeaa8. For each cell it calls FUN_004dedf0 with EAX = the cell and the
context pushed as its one stack argument.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_EAX

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
LIMIT = 20000


FUNC = 0x004DF480
LOWER_WALL = 0x004DEDF0
SIDE_OFF = 0xEAB0
CELLS_OFF = 0xEAA8
CELL = 0x24


class Rig:
    def __init__(self, machine):
        self.reset()
        machine.hook(LOWER_WALL, self._on_cell, 1)

    def reset(self):
        self.calls = []

    def _on_cell(self, e):
        self.calls.append((e.mu.reg_read(UC_X86_REG_EAX), e.arg(0)))
        return 0


def run_case(machine, case):
    side = case["side"]
    n = (side * side) & 0xFFFFFFFF
    ctx = machine.alloc(0xEB00)
    cells = machine.alloc(CELL * max(n, 1) + 16)
    machine.w32(ctx + SIDE_OFF, side)
    machine.w32(ctx + CELLS_OFF, cells)
    rig = getattr(machine, "_oracle_rig", None)
    if rig is None:
        rig = Rig(machine)
        machine._oracle_rig = rig
    else:
        rig.reset()
    machine.call(FUNC, ecx=ctx, limit=LIMIT, require_return=True)
    return [(("cell", (a - cells) // CELL) if (a - cells) % CELL == 0 and cells <= a < cells + CELL * max(n, 1) else a,
             "context" if c == ctx else c) for a, c in rig.calls]


def model(case, step=CELL, square=True, pass_ctx=True):
    side = case["side"]
    n = ((side * side) if square else side) & 0xFFFFFFFF
    return [(("cell", (i * step) // CELL), "context" if pass_ctx else 1) for i in range(n)]


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "not_squared":
        return model(case, square=False)
    if name == "stride_20":
        return model(case, step=0x20)
    if name == "no_context_arg":
        return model(case, pass_ctx=False)
    if name == "one_extra_cell":
        out = model(case)
        n = (case["side"] * case["side"]) & 0xFFFFFFFF
        return out + [(("cell", n), "context")]
    raise ValueError(name)


MUTATIONS = {
    "not_squared": "cell count is the side, not side squared",
    "stride_20": "cells stepped by 0x20 instead of 0x24",
    "no_context_arg": "context not passed to FUN_004dedf0",
    "one_extra_cell": "one cell more than side squared drawn",
}

FIXED_CASES = [
    {"side": 0},
    {"side": 1},
    {"side": 2},
    {"side": 3},
    {"side": 5},
]


def make_case(rng):
    return {"side": rng.randrange(0, 7)}


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", default=os.environ.get("D2_GAME_EXE", ""))
    ap.add_argument("--count", type=int, default=30)
    ap.add_argument("--seed", type=int, default=523)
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
    results = []
    fails = []
    for idx, case in enumerate(cases):
        actual = run_case(machine, case)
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
    print(f"PASS: lower_walls_draw ({len(cases)} cases, {len(MUTATIONS)} mutants)")


if __name__ == "__main__":
    main()
