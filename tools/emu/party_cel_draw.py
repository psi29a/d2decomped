# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00499fc0 (party_cel_draw) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python party_cel_draw.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_00499fc0

FUN_00499fc0 (0x00499fc0..0x0049a014, 85 bytes) draws one party cel: EAX the y, three stack arguments (ret 0xc), the cel, an x offset and the frame. It zeroes a 0x48-byte cel record with FUN_00681ef0, stores the frame at +0, the cel at +0x34 and 0 at +0x40, and draws it with FUN_004f6480(record, DAT_007a2858 + offset, y - DAT_007a285c, -1, 5, 0). The memset and the draw are stubbed and recorded.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
LIMIT = 4000

STATE = {}
CALLS = []


def on_memset(e):
    dst, val, n = e.arg(0), e.arg(1), e.arg(2)
    e.mu.mem_write(dst, bytes([val & 0xFF]) * n)
    CALLS.append(("memset", n, val))
    return dst


def on_draw(e):
    cel = e.arg(0)
    CALLS.append(("draw", e.r32(cel), e.r32(cel + 0x34), e.r32(cel + 0x40),
                  e.arg(1), e.arg(2), e.arg(3), e.arg(4), e.arg(5)))
    return 0

FUNC = 0x00499FC0
MEMSET = 0x00681EF0
DRAW = 0x004F6480
PANEL_X = 0x007A2858
PANEL_Y = 0x007A285C


def setup(machine):
    machine.hook(MEMSET, on_memset, 0)
    machine.hook(DRAW, on_draw, 6)


def run_case(machine, case):
    CALLS.clear()
    machine.w32(PANEL_X, case["px"])
    machine.w32(PANEL_Y, case["py"])
    machine.call(FUNC, case["cel"], case["dx"], case["frame"], limit=LIMIT, require_return=True,
                 regs={"eax": case["y"]})
    return list(CALLS)


def model(case, mode=5, fill=0):
    x = (case["px"] + case["dx"]) & 0xFFFFFFFF
    y = (case["y"] - case["py"]) & 0xFFFFFFFF
    return [("memset", 0x48, fill),
            ("draw", case["frame"], case["cel"], 0, x, y, 0xFFFFFFFF, mode, 0)]


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "mode_4":
        return model(case, mode=4)
    if name == "y_added":
        return model(dict(case, py=(-case["py"]) & 0xFFFFFFFF))
    if name == "x_minus":
        return model(dict(case, dx=(-case["dx"]) & 0xFFFFFFFF))
    if name == "frame_cel_swapped":
        return model(dict(case, frame=case["cel"], cel=case["frame"]))
    raise ValueError(name)


MUTATIONS = {
    "mode_4": "draw mode 4 instead of 5",
    "y_added": "panel y added to y instead of subtracted",
    "x_minus": "the second argument subtracted from panel x",
    "frame_cel_swapped": "the cel and the frame stored swapped",
}

FIXED_CASES = [
    {"px": 0, "py": 0, "cel": 0x1000, "dx": 0, "frame": 0, "y": 0},
    {"px": 0x50, "py": 0x20, "cel": 0x2000, "dx": 0xC, "frame": 3, "y": 0x100},
    {"px": 0xFFFFFF00, "py": 0x7FFFFFFF, "cel": 0xFFFFFFFF, "dx": 0x200, "frame": 7, "y": 0},
    {"px": 10, "py": 0xFFFFFF00, "cel": 1, "dx": 0xFFFFFFFF, "frame": 0x80000000, "y": 5},
]


def make_case(rng):
    return {k: rng.choice([0, 1, 0x20, 0xC, 0x7FFFFFFF, 0xFFFFFFFF, rng.randrange(1 << 32)])
            for k in ("px", "py", "cel", "dx", "frame", "y")}


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", default=os.environ.get("D2_GAME_EXE", ""))
    ap.add_argument("--count", type=int, default=30)
    ap.add_argument("--seed", type=int, default=600)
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
    print(f"PASS: party_cel_draw ({len(cases)} cases, {len(MUTATIONS)} mutants)")


if __name__ == "__main__":
    main()
