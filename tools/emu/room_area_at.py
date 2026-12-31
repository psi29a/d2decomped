# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0066ce30 (room_area_at) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python room_area_at.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_0066ce30

FUN_0066ce30 (0x0066ce30..0x0066ceae, 127 bytes) finds the area record at a
subtile of a room: ECX the room, EDX the x, one stack word the y (ret 4).
It takes the room's logicals (+0x64). When their flags (+0) have bit 0, the
area is the single record at +0x30. Otherwise it looks up
FUN_0067c570(logicals +0x1c, x / 5 - room +0x34, y / 5 - room +0x38), the
divisions signed. It answers the area's +0x28, or -1 when there is no area.
FUN_0067c570 is stubbed and recorded.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
LIMIT = 4000
SEED = 696
NAME = "room_area_at"

FUNC = 0x0066CE30
GRID = 0x0067C570

STATE = {}
CALLS = []


def on_grid(e):
    CALLS.append(("grid", e.mu.reg_read(UC_X86_REG_ECX) == STATE["logicals"] + 0x1C,
                  e.mu.reg_read(UC_X86_REG_EDX), e.arg(0)))
    return STATE["cell"]


def setup(machine):
    machine.hook(GRID, on_grid, 1)


def run_case(machine, case):
    CALLS.clear()
    room = machine.alloc(0x80)
    logicals = machine.alloc(0x40)
    single = machine.alloc(0x30)
    cell = machine.alloc(0x30) if case["cell"] else 0
    machine.w32(room + 0x64, logicals)
    machine.w32(room + 0x34, case["ox"])
    machine.w32(room + 0x38, case["oy"])
    machine.w32(logicals, case["flags"])
    machine.w32(logicals + 0x30, single if case["single"] else 0)
    machine.w32(single + 0x28, case["single_id"])
    if cell:
        machine.w32(cell + 0x28, case["cell_id"])
    STATE.update(logicals=logicals, cell=cell)
    answer = machine.call(FUNC, case["y"], ecx=room, edx=case["x"], limit=LIMIT, require_return=True)
    return answer, list(CALLS)


def s32(v):
    v &= 0xFFFFFFFF
    return v - (1 << 32) if v & 0x80000000 else v


def div5(v):
    q = abs(s32(v)) // 5
    return -q if s32(v) < 0 else q


def model(case, divisor_shift=False, flag=1):
    calls = []
    if case["flags"] & flag:
        return (case["single_id"] if case["single"] else 0xFFFFFFFF), calls
    gx = (div5(case["x"]) - s32(case["ox"])) & 0xFFFFFFFF
    gy = (div5(case["y"]) - s32(case["oy"])) & 0xFFFFFFFF
    calls.append(("grid", True, gx, gy))
    return (case["cell_id"] if case["cell"] else 0xFFFFFFFF), calls


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "flag_bit_1":
        return model(case, flag=2)
    if name == "origin_not_subtracted":
        calls = []
        if case["flags"] & 1:
            return (case["single_id"] if case["single"] else 0xFFFFFFFF), calls
        calls.append(("grid", True, div5(case["x"]) & 0xFFFFFFFF, div5(case["y"]) & 0xFFFFFFFF))
        return (case["cell_id"] if case["cell"] else 0xFFFFFFFF), calls
    if name == "divide_by_4":
        calls = []
        if case["flags"] & 1:
            return (case["single_id"] if case["single"] else 0xFFFFFFFF), calls
        def d4(v):
            q = abs(s32(v)) // 4
            return -q if s32(v) < 0 else q
        gx = (d4(case["x"]) - s32(case["ox"])) & 0xFFFFFFFF
        gy = (d4(case["y"]) - s32(case["oy"])) & 0xFFFFFFFF
        calls.append(("grid", True, gx, gy))
        return (case["cell_id"] if case["cell"] else 0xFFFFFFFF), calls
    if name == "missing_is_zero":
        answer, calls = model(case)
        if answer == 0xFFFFFFFF:
            answer = 0
        return answer, calls
    raise ValueError(name)


MUTATIONS = {
    "flag_bit_1": "logicals flag bit 1 selects the single area",
    "origin_not_subtracted": "room origin +0x34 / +0x38 not subtracted",
    "divide_by_4": "subtiles divided by 4 instead of 5",
    "missing_is_zero": "missing area answered as 0 instead of -1",
}

FIXED_CASES = [
    {"flags": 1, "single": True, "single_id": 7, "cell": True, "cell_id": 9, "x": 10, "y": 20, "ox": 1, "oy": 2},
    {"flags": 1, "single": False, "single_id": 7, "cell": True, "cell_id": 9, "x": 10, "y": 20, "ox": 1, "oy": 2},
    {"flags": 0, "single": True, "single_id": 7, "cell": True, "cell_id": 9, "x": 10, "y": 20, "ox": 1, "oy": 2},
    {"flags": 0, "single": True, "single_id": 7, "cell": False, "cell_id": 9, "x": 10, "y": 20, "ox": 1, "oy": 2},
    {"flags": 2, "single": True, "single_id": 7, "cell": True, "cell_id": 9, "x": 10, "y": 20, "ox": 1, "oy": 2},
    {"flags": 0, "single": True, "single_id": 7, "cell": True, "cell_id": 9, "x": 0xFFFFFFF6, "y": 0xFFFFFFFB,
     "ox": 0, "oy": 0},
    {"flags": 0, "single": True, "single_id": 7, "cell": True, "cell_id": 9, "x": 4, "y": 5, "ox": 0, "oy": 0},
    {"flags": 3, "single": True, "single_id": 8, "cell": False, "cell_id": 0, "x": 0, "y": 0, "ox": 0, "oy": 0},
]


def make_case(rng):
    def pick():
        return rng.choice([rng.randrange(-50, 200), rng.randrange(1 << 32)])
    return {"flags": rng.choice([0, 0, 1, 2, 3]), "single": rng.random() < 0.8, "single_id": rng.randrange(1 << 32),
            "cell": rng.random() < 0.7, "cell_id": rng.randrange(1 << 32),
            "x": pick(), "y": pick(), "ox": rng.randrange(-5, 20), "oy": rng.randrange(-5, 20)}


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
