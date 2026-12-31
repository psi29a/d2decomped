# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_004a2630 (quest_slot_hit) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python quest_slot_hit.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_004a2630

FUN_004a2630 (0x004a2630..0x004a268f, 96 bytes) finds the quest log slot
under the mouse, EBX x and EDI y. The slot count DAT_007bf2a0 must be at
most 6. It walks the count slots of the table at 0x723ea8 (16 bytes each,
hit box top-left x at +8 and y at +0xc) and returns the first index whose
box contains the point, x in [x0, x0 + 0x38) and y in [y0, y0 + 0x34)
(signed), or -1 when none does or the count is not positive.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
LIMIT = 4000

FUNC = 0x004A2630
COUNT = 0x007BF2A0
TABLE = 0x00723EB0


def setup(machine):
    pass


def run_case(machine, case):
    machine.w32(COUNT, case["n"])
    for i, (x0, y0) in enumerate(case["slots"]):
        machine.w32(TABLE + 16 * i, x0 & 0xFFFFFFFF)
        machine.w32(TABLE + 16 * i + 4, y0 & 0xFFFFFFFF)
    eax = machine.call(FUNC, limit=LIMIT, require_return=True,
                       regs={"ebx": case["x"] & 0xFFFFFFFF, "edi": case["y"] & 0xFFFFFFFF})
    return eax if eax < 0x80000000 else eax - (1 << 32)


def model(case, w=0x38, h=0x34):
    n = case["n"]
    if n <= 0:
        return -1
    for i in range(min(n, len(case["slots"]))):
        x0, y0 = case["slots"][i]
        if x0 <= case["x"] < x0 + w and y0 <= case["y"] < y0 + h:
            return i
    return -1


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "width_39":
        return model(case, w=0x39)
    if name == "height_35":
        return model(case, h=0x35)
    if name == "x_exclusive":
        n = case["n"]
        if n > 0:
            for i in range(min(n, len(case["slots"]))):
                x0, y0 = case["slots"][i]
                if x0 < case["x"] < x0 + 0x38 and y0 <= case["y"] < y0 + 0x34:
                    return i
        return -1
    if name == "y_inclusive_top":
        n = case["n"]
        if n > 0:
            for i in range(min(n, len(case["slots"]))):
                x0, y0 = case["slots"][i]
                if x0 <= case["x"] < x0 + 0x38 and y0 <= case["y"] <= y0 + 0x34:
                    return i
        return -1
    raise ValueError(name)


MUTATIONS = {
    "width_39": "box width 0x39",
    "height_35": "box height 0x35",
    "x_exclusive": "left edge excluded",
    "y_inclusive_top": "bottom edge included",
}

SLOTS = [(10, 20), (100, 20), (190, 20), (10, 120), (100, 120), (190, 120)]

FIXED_CASES = [
    {"n": 6, "slots": SLOTS, "x": 10, "y": 20},
    {"n": 6, "slots": SLOTS, "x": 10 + 0x38, "y": 20},
    {"n": 6, "slots": SLOTS, "x": 10 + 0x37, "y": 20},
    {"n": 6, "slots": SLOTS, "x": 100, "y": 20 + 0x34},
    {"n": 6, "slots": SLOTS, "x": 100, "y": 20 + 0x33},
    {"n": 6, "slots": SLOTS, "x": 9, "y": 20},
    {"n": 0, "slots": SLOTS, "x": 10, "y": 20},
    {"n": 6, "slots": SLOTS, "x": 195, "y": 125},
    {"n": 2, "slots": SLOTS, "x": 195, "y": 25},
    {"n": 6, "slots": SLOTS, "x": -5, "y": -5},
]


def make_case(rng):
    i = rng.randrange(6)
    x0, y0 = SLOTS[i]
    return {"n": rng.choice([0, 1, 2, 3, 4, 5, 6, 6]), "slots": SLOTS,
            "x": x0 + rng.randrange(-2, 0x3B), "y": y0 + rng.randrange(-2, 0x37)}


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", default=os.environ.get("D2_GAME_EXE", ""))
    ap.add_argument("--count", type=int, default=30)
    ap.add_argument("--seed", type=int, default=625)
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
        case["_actual"] = actual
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
    print(f"PASS: quest_slot_hit ({len(cases)} cases, {len(MUTATIONS)} mutants)")


if __name__ == "__main__":
    main()
