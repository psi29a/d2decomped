# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0048a000 (transmute_button_hit) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python transmute_button_hit.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_0048a000

FUN_0048a000 (0x0048a000..0x0048a046, 71 bytes): EAX the mouse x, EDX the
mouse y. With left = DAT_007a2858 and bottom = DAT_007a285c + DAT_00711470,
it returns 1 when left + 0x90 < x < left + 0xb8 and
bottom - 0xdf < y < bottom - 0xb7 (signed compares, bounds exclusive),
else 0.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x0048A000
LEFT = 0x007A2858
BOTTOM_A = 0x007A285C
BOTTOM_B = 0x00711470
LIMIT = 2000


def run_case(machine, case):
    machine.w32(LEFT, case["left"])
    machine.w32(BOTTOM_A, case["bottom_a"])
    machine.w32(BOTTOM_B, case["bottom_b"])
    return machine.call(FUNC, edx=case["y"], regs={"eax": case["x"]}, limit=LIMIT, require_return=True)


def model(case, inclusive=False, swap_axes=False, drop_b=False):
    x, y = case["x"], case["y"]
    if swap_axes:
        x, y = y, x
    left = case["left"]
    bottom = case["bottom_a"] + (0 if drop_b else case["bottom_b"])
    if inclusive:
        xin = left + 0x90 <= x <= left + 0xB8
        yin = bottom - 0xDF <= y <= bottom - 0xB7
    else:
        xin = left + 0x90 < x < left + 0xB8
        yin = bottom - 0xDF < y < bottom - 0xB7
    return 1 if xin and yin else 0


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "inclusive_bounds":
        return model(case, inclusive=True)
    if name == "swap_axes":
        return model(case, swap_axes=True)
    if name == "drop_offset":
        return model(case, drop_b=True)
    if name == "always_one":
        return 1
    raise ValueError(name)


MUTATIONS = {
    "inclusive_bounds": "the four bounds counted as inside",
    "swap_axes": "x tested against the vertical box and y against the horizontal one",
    "drop_offset": "DAT_00711470 left out of the bottom",
    "always_one": "returns 1 everywhere",
}


def box(left, ba, bb, dx, dy):
    bottom = ba + bb
    return {"left": left, "bottom_a": ba, "bottom_b": bb, "x": left + dx, "y": bottom + dy}


FIXED_CASES = [
    box(100, 300, 20, 0xA0, -0xC0),
    box(100, 300, 20, 0x90, -0xC0),
    box(100, 300, 20, 0x91, -0xC0),
    box(100, 300, 20, 0xB8, -0xC0),
    box(100, 300, 20, 0xB7, -0xC0),
    box(100, 300, 20, 0xA0, -0xDF),
    box(100, 300, 20, 0xA0, -0xDE),
    box(100, 300, 20, 0xA0, -0xB7),
    box(100, 300, 20, 0xA0, -0xB8),
    box(0, 0, 0, 0xA0, -0xC0),
    box(100, 300, 0, 0xA0, -0xC0),
    {"left": 100, "bottom_a": 300, "bottom_b": 20, "x": 320 - 0xC0, "y": 100 + 0xA0},
]


def make_case(rng):
    left = rng.randrange(0, 400)
    ba = rng.randrange(0, 300)
    bb = rng.randrange(0, 300)
    bottom = ba + bb
    x = left + rng.choice([0x90, 0x91, 0xB7, 0xB8, rng.randrange(0x80, 0xC8)])
    y = bottom + rng.choice([-0xDF, -0xDE, -0xB8, -0xB7, -rng.randrange(0xA0, 0xF0)])
    return {"left": left, "bottom_a": ba, "bottom_b": bb, "x": x, "y": y}


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", default=os.environ.get("D2_GAME_EXE", ""))
    ap.add_argument("--count", type=int, default=30)
    ap.add_argument("--seed", type=int, default=573)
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
    print(f"PASS: transmute_button_hit ({len(cases)} cases, {len(MUTATIONS)} mutants)")


if __name__ == "__main__":
    main()
