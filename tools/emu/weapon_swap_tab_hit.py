# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00486860 (weapon_swap_tab_hit) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python weapon_swap_tab_hit.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_00486860

FUN_00486860 (0x00486860..0x004868ac, 77 bytes) takes y in EAX and x in EDX
and returns 1 when the point is on either weapon-swap tab. The first tab is
x in [DAT_007bccbc, DAT_007bccc0] and y in [DAT_007bccc4 - 0x18,
DAT_007bccc4); the second is x in [DAT_007bcca8, DAT_007bccac] and y in
[DAT_007bccb0 - 0x18, DAT_007bccb0). Otherwise it returns 0.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
LIMIT = 2000
SEED = 585
NAME = "weapon_swap_tab_hit"

FUNC = 0x00486860
TAB1 = (0x007BCCBC, 0x007BCCC0, 0x007BCCC4)
TAB2 = (0x007BCCA8, 0x007BCCAC, 0x007BCCB0)


def setup(machine):
    pass


def run_case(machine, case):
    for addrs, tab in zip((TAB1, TAB2), (case["tab1"], case["tab2"]), strict=True):
        for a, v in zip(addrs, tab, strict=True):
            machine.w32(a, v)
    return machine.call(FUNC, regs={"eax": case["y"], "edx": case["x"]}, limit=LIMIT, require_return=True)


def inside(x, y, tab, height=0x18, right_inclusive=True, top_inclusive=True):
    left, right, bottom = tab
    if x < left or (x > right if right_inclusive else x >= right):
        return False
    if y < bottom - height or (y >= bottom if top_inclusive else y > bottom):
        return False
    return True


def model(case, **kw):
    return 1 if inside(case["x"], case["y"], case["tab1"], **kw) or inside(case["x"], case["y"], case["tab2"], **kw) else 0


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "height_17":
        return model(case, height=0x17)
    if name == "right_exclusive":
        return model(case, right_inclusive=False)
    if name == "bottom_inclusive":
        return model(case, top_inclusive=False)
    if name == "first_tab_only":
        return 1 if inside(case["x"], case["y"], case["tab1"]) else 0
    raise ValueError(name)


MUTATIONS = {
    "height_17": "tab height 0x17 instead of 0x18",
    "right_exclusive": "right edge excluded",
    "bottom_inclusive": "bottom edge included",
    "first_tab_only": "second tab not tested",
}

T1 = [100, 140, 300]
T2 = [200, 240, 300]
FIXED_CASES = [
    {"x": 100, "y": 300 - 0x18, "tab1": T1, "tab2": T2},
    {"x": 140, "y": 299, "tab1": T1, "tab2": T2},
    {"x": 141, "y": 290, "tab1": T1, "tab2": T2},
    {"x": 120, "y": 300, "tab1": T1, "tab2": T2},
    {"x": 120, "y": 300 - 0x19, "tab1": T1, "tab2": T2},
    {"x": 200, "y": 290, "tab1": T1, "tab2": T2},
    {"x": 240, "y": 282, "tab1": T1, "tab2": T2},
    {"x": 241, "y": 290, "tab1": T1, "tab2": T2},
    {"x": 220, "y": 300, "tab1": T1, "tab2": T2},
    {"x": 99, "y": 290, "tab1": T1, "tab2": T2},
]


def make_case(rng):
    t1 = [rng.randrange(50, 150), 0, rng.randrange(100, 400)]
    t1[1] = t1[0] + rng.randrange(10, 60)
    t2 = [t1[1] + rng.randrange(10, 60), 0, t1[2] + rng.randrange(-20, 20)]
    t2[1] = t2[0] + rng.randrange(10, 60)
    tab = rng.choice([t1, t2])
    x = rng.choice([tab[0] - 1, tab[0], tab[1], tab[1] + 1, rng.randrange(tab[0], tab[1] + 1)])
    y = rng.choice([tab[2] - 0x18, tab[2] - 0x19, tab[2] - 1, tab[2], rng.randrange(tab[2] - 0x18, tab[2])])
    return {"x": x, "y": y, "tab1": t1, "tab2": t2}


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
