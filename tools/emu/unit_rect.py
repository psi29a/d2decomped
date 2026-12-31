# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0064d0d0 (unit_rect) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python unit_rect.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_0064d0d0

FUN_0064d0d0 (0x0064d0d0..0x0064d0fd, 48 bytes) builds a unit's rect. The
output rect pointer is in EAX, x in ECX, the y size in EDX, and y and the x
size are two stack arguments (ret 8). With halves taken by unsigned shifts it
writes left = x - xsize/2 at +0x00, top = y - ysize/2 at +0x04,
right = left + xsize - 1 at +0x08 and bottom = top + ysize - 1 at +0x0c.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
LIMIT = 2000


FUNC = 0x0064D0D0
M32 = 0xFFFFFFFF


def run_case(machine, case):
    out = machine.alloc(0x10)
    machine.call(FUNC, case["y"], case["xsize"], ecx=case["x"], edx=case["ysize"],
                 regs={"eax": out}, limit=LIMIT, require_return=True)
    return tuple(machine.r32(out + 4 * i) for i in range(4))


def model(case, minus_one=1, swap_sizes=False, signed=False):
    x, y = case["x"], case["y"]
    xs, ys = case["xsize"], case["ysize"]
    if swap_sizes:
        xs, ys = ys, xs
    hx = (xs >> 1) if not signed else xs // 2
    hy = (ys >> 1) if not signed else ys // 2
    left = (x - hx) & M32
    top = (y - hy) & M32
    right = (left + xs - minus_one) & M32
    bottom = (top + ys - minus_one) & M32
    return left, top, right, bottom


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "exclusive_end":
        return model(case, minus_one=0)
    if name == "swap_sizes":
        return model(case, swap_sizes=True)
    if name == "no_half":
        x, y, xs, ys = case["x"], case["y"], case["xsize"], case["ysize"]
        return x, y, (x + xs - 1) & M32, (y + ys - 1) & M32
    if name == "swap_left_top":
        left, top, right, bottom = model(case)
        return top, left, right, bottom
    raise ValueError(name)


MUTATIONS = {
    "exclusive_end": "right and bottom not made inclusive (no -1)",
    "swap_sizes": "x size and y size swapped",
    "no_half": "half the size not subtracted from the position",
    "swap_left_top": "left and top stored in swapped slots",
}

FIXED_CASES = [
    {"x": 100, "y": 200, "xsize": 3, "ysize": 2},
    {"x": 0, "y": 0, "xsize": 1, "ysize": 1},
    {"x": 50, "y": 60, "xsize": 2, "ysize": 5},
    {"x": 1, "y": 1, "xsize": 0, "ysize": 0},
    {"x": 0xFFFFFFFF, "y": 0x7FFFFFFF, "xsize": 0xFFFFFFFF, "ysize": 9},
]


def make_case(rng):
    return {
        "x": rng.randrange(1 << 32),
        "y": rng.randrange(1 << 32),
        "xsize": rng.randrange(0, 64),
        "ysize": rng.randrange(0, 64),
    }


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", default=os.environ.get("D2_GAME_EXE", ""))
    ap.add_argument("--count", type=int, default=30)
    ap.add_argument("--seed", type=int, default=527)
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
    print(f"PASS: unit_rect ({len(cases)} cases, {len(MUTATIONS)} mutants)")


if __name__ == "__main__":
    main()
