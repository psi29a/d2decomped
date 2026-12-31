# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0049aa50 (party_box_inside) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python party_box_inside.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_0049aa50

FUN_0049aa50 (0x0049aa50..0x0049aa9e, 79 bytes) takes four stack words
(ret 0x10): x, bottom, width and height. The cursor is FUN_00468730 (x) and
FUN_00468740 (y). It returns 1 when the cursor x is in
[DAT_007a2858 + x, DAT_007a2858 + x + width] and the cursor y is in
[bottom - DAT_007a285c - height, bottom - DAT_007a285c], else 0.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
LIMIT = 2000
SEED = 589
NAME = "party_box_inside"

FUNC = 0x0049AA50
MOUSE_X = 0x007A6AB0
MOUSE_Y = 0x007A6AAC
DX = 0x007A2858
DY = 0x007A285C


def setup(machine):
    pass


def run_case(machine, case):
    machine.w32(MOUSE_X, case["mx"])
    machine.w32(MOUSE_Y, case["my"])
    machine.w32(DX, case["dx"])
    machine.w32(DY, case["dy"])
    return machine.call(FUNC, case["x"], case["bottom"], case["w"], case["h"], limit=LIMIT, require_return=True)


def s32(v):
    v &= 0xFFFFFFFF
    return v - 0x100000000 if v >= 0x80000000 else v


def model(case, right_inclusive=True, top_inclusive=True):
    left = s32(case["dx"] + case["x"])
    right = s32(left + case["w"])
    bottom = s32(case["bottom"] - case["dy"])
    top = s32(bottom - case["h"])
    mx, my = s32(case["mx"]), s32(case["my"])
    if mx < left or (mx > right if right_inclusive else mx >= right):
        return 0
    if my < top or (my > bottom if top_inclusive else my >= bottom):
        return 0
    return 1


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "right_exclusive":
        return model(case, right_inclusive=False)
    if name == "bottom_exclusive":
        return model(case, top_inclusive=False)
    if name == "no_dx":
        c = dict(case)
        c["dx"] = 0
        return model(c)
    if name == "height_down":
        c = dict(case)
        c["h"] = -case["h"]
        return model(c)
    raise ValueError(name)


MUTATIONS = {
    "right_exclusive": "right edge excluded",
    "bottom_exclusive": "bottom edge excluded",
    "no_dx": "panel offset DAT_007a2858 not added",
    "height_down": "height added below the bottom instead of subtracted",
}

FIXED_CASES = [
    {"mx": 110, "my": 190, "dx": 10, "dy": 5, "x": 100, "bottom": 200, "w": 30, "h": 20},
    {"mx": 140, "my": 195, "dx": 10, "dy": 5, "x": 100, "bottom": 200, "w": 30, "h": 20},
    {"mx": 141, "my": 190, "dx": 10, "dy": 5, "x": 100, "bottom": 200, "w": 30, "h": 20},
    {"mx": 109, "my": 190, "dx": 10, "dy": 5, "x": 100, "bottom": 200, "w": 30, "h": 20},
    {"mx": 120, "my": 175, "dx": 10, "dy": 5, "x": 100, "bottom": 200, "w": 30, "h": 20},
    {"mx": 120, "my": 174, "dx": 10, "dy": 5, "x": 100, "bottom": 200, "w": 30, "h": 20},
    {"mx": 120, "my": 196, "dx": 10, "dy": 5, "x": 100, "bottom": 200, "w": 30, "h": 20},
    {"mx": 120, "my": 190, "dx": 0, "dy": 0, "x": 100, "bottom": 200, "w": 30, "h": 20},
]


def make_case(rng):
    c = {"dx": rng.randrange(-20, 40), "dy": rng.randrange(-20, 40), "x": rng.randrange(0, 300),
         "bottom": rng.randrange(50, 400), "w": rng.randrange(0, 60), "h": rng.randrange(0, 40)}
    left = c["dx"] + c["x"]
    bottom = c["bottom"] - c["dy"]
    c["mx"] = rng.choice([left - 1, left, left + c["w"], left + c["w"] + 1, rng.randrange(left - 5, left + c["w"] + 6)])
    c["my"] = rng.choice([bottom - c["h"] - 1, bottom - c["h"], bottom, bottom + 1,
                          rng.randrange(bottom - c["h"] - 5, bottom + 6)])
    for k in ("dx", "dy", "mx", "my"):
        c[k] &= 0xFFFFFFFF
    return c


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
            if not any(mutated_predict(mname, c) != a for c, a in zip(cases, results, strict=True)):
                fails.append(f"mutant escaped: {mname} ({desc})")

    if fails:
        for line in fails:
            print("FAIL:", line)
        raise SystemExit(1)
    print(f"PASS: {NAME} ({len(cases)} cases, {len(MUTATIONS)} mutants)")


if __name__ == "__main__":
    main()
