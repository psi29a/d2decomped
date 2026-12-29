# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00497780 (menu_button_hit) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python menu_button_hit.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_00497780

FUN_00497780 (0x00497780..0x004977b3, 52 bytes) takes the mouse x in ECX and
the mouse y in ESI and returns 1 when the point is on the game menu button,
else 0. With W = DAT_0071146c and H = DAT_00711470 (signed), the button is
x in [W/2 - 8, W/2 + 5] and y in [H - 0x27, H - 0xd], all bounds inclusive;
W/2 truncates toward zero.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
LIMIT = 1000

FUNC = 0x00497780
WIDTH = 0x0071146C
HEIGHT = 0x00711470


def s32(v):
    v &= 0xFFFFFFFF
    return v - (1 << 32) if v & 0x80000000 else v


def run_case(machine, case):
    machine.w32(WIDTH, case["w"])
    machine.w32(HEIGHT, case["h"])
    eax = machine.call(FUNC, ecx=case["x"] & 0xFFFFFFFF, limit=LIMIT, require_return=True,
                       regs={"esi": case["y"] & 0xFFFFFFFF})
    return eax


def model(case, left=-8, right=5, top=-0x27, bottom=-0x0D, swap=False):
    w = s32(case["w"])
    h = s32(case["h"])
    half = int(w / 2)
    x = s32(case["x"])
    y = s32(case["y"])
    if swap:
        x, y = y, x
    if x < half + left or x > half + right:
        return 0
    if y < h + top or y > h + bottom:
        return 0
    return 1


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "left_7":
        return model(case, left=-7)
    if name == "right_6":
        return model(case, right=6)
    if name == "top_26":
        return model(case, top=-0x26)
    if name == "bottom_0e":
        return model(case, bottom=-0x0E)
    if name == "swap_xy":
        return model(case, swap=True)
    raise ValueError(name)


MUTATIONS = {
    "left_7": "left edge at W/2 - 7",
    "right_6": "right edge at W/2 + 6",
    "top_26": "top edge at H - 0x26",
    "bottom_0e": "bottom edge at H - 0xe",
    "swap_xy": "x and y swapped",
}


def fixed():
    out = []
    for w, h in ((800, 600), (640, 480), (801, 601)):
        half = int(w / 2)
        for x in (half - 9, half - 8, half - 7, half, half + 5, half + 6):
            for y in (h - 0x28, h - 0x27, h - 0x26, h - 0x0D, h - 0x0C):
                out.append({"w": w, "h": h, "x": x, "y": y})
    out.append({"w": -801 & 0xFFFFFFFF, "h": 600, "x": -400, "y": 580})
    return out


FIXED_CASES = fixed()


def make_case(rng):
    w = rng.choice([800, 640, 1024])
    h = rng.choice([600, 480, 768])
    return {"w": w, "h": h, "x": w // 2 + rng.randrange(-12, 10), "y": h + rng.randrange(-0x2C, -8)}

def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", default=os.environ.get("D2_GAME_EXE", ""))
    ap.add_argument("--count", type=int, default=len(FIXED_CASES) + 30)
    ap.add_argument("--seed", type=int, default=538)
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
    print(f"PASS: menu_button_hit ({len(cases)} cases, {len(MUTATIONS)} mutants)")


if __name__ == "__main__":
    main()
