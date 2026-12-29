# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00486820 (coin_box_hit) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python coin_box_hit.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_00486820

FUN_00486820 (0x00486820..0x0048685d, 64 bytes) takes the box left in EAX
and the box bottom in EBX, plus the stack width and height (ret 8). It reads
the mouse x (FUN_00468730) and y (FUN_00468740) and returns 1 when
left <= x <= left + width and bottom - height <= y <= bottom, all inclusive,
else 0. The comparisons are signed.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
LIMIT = 1000

FUNC = 0x00486820
MOUSE_X = 0x00468730
MOUSE_Y = 0x00468740


class Rig:
    def __init__(self, machine, case):
        self.reset(case)
        machine.hook(MOUSE_X, lambda e: self.case["mx"] & 0xFFFFFFFF, 0)
        machine.hook(MOUSE_Y, lambda e: self.case["my"] & 0xFFFFFFFF, 0)

    def reset(self, case):
        self.case = case


def s32(v):
    v &= 0xFFFFFFFF
    return v - (1 << 32) if v & 0x80000000 else v


def run_case(machine, case):
    rig = getattr(machine, "_oracle_rig", None)
    if rig is None:
        rig = Rig(machine, case)
        machine._oracle_rig = rig
    else:
        rig.reset(case)
    eax = machine.call(FUNC, case["w"] & 0xFFFFFFFF, case["h"] & 0xFFFFFFFF, limit=LIMIT,
                       require_return=True,
                       regs={"eax": case["left"] & 0xFFFFFFFF, "ebx": case["bottom"] & 0xFFFFFFFF})
    return eax


def model(case, strict_left=False, strict_right=False, strict_top=False, strict_bottom=False):
    left = s32(case["left"])
    bottom = s32(case["bottom"])
    w = s32(case["w"])
    h = s32(case["h"])
    x = s32(case["mx"])
    y = s32(case["my"])
    if x < left or (strict_left and x == left):
        return 0
    if x > left + w or (strict_right and x == left + w):
        return 0
    if y < bottom - h or (strict_top and y == bottom - h):
        return 0
    if y > bottom or (strict_bottom and y == bottom):
        return 0
    return 1


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "strict_left":
        return model(case, strict_left=True)
    if name == "strict_right":
        return model(case, strict_right=True)
    if name == "strict_top":
        return model(case, strict_top=True)
    if name == "strict_bottom":
        return model(case, strict_bottom=True)
    raise ValueError(name)


MUTATIONS = {
    "strict_left": "left edge excluded",
    "strict_right": "right edge excluded",
    "strict_top": "top edge excluded",
    "strict_bottom": "bottom edge excluded",
}


def fixed():
    out = []
    left, bottom, w, h = 153, 120, 20, 18
    for x in (left - 1, left, left + 1, left + w, left + w + 1):
        for y in (bottom - h - 1, bottom - h, bottom - h + 1, bottom, bottom + 1):
            out.append({"left": left, "bottom": bottom, "w": w, "h": h, "mx": x, "my": y})
    return out


FIXED_CASES = fixed()


def make_case(rng):
    left = rng.randrange(0, 700)
    bottom = rng.randrange(20, 580)
    w = rng.choice([20, 18, 30])
    h = rng.choice([18, 20])
    return {"left": left, "bottom": bottom, "w": w, "h": h,
            "mx": left + rng.randrange(-2, w + 3), "my": bottom - h + rng.randrange(-2, h + 3)}

def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", default=os.environ.get("D2_GAME_EXE", ""))
    ap.add_argument("--count", type=int, default=30)
    ap.add_argument("--seed", type=int, default=555)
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
    print(f"PASS: coin_box_hit ({len(cases)} cases, {len(MUTATIONS)} mutants)")


if __name__ == "__main__":
    main()
