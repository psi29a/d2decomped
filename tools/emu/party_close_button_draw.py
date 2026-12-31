# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0049a950 (party_close_button_draw) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python party_close_button_draw.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_0049a950

FUN_0049a950 (0x0049a950..0x0049a9af, 96 bytes) draws the party panel's
close button. It zeroes a 0x48-byte cel request (memset), stores at its +0
the frame 10, or 11 when DAT_007bf030 is nonzero, stores FUN_00454600() at
its +0x34 and 0 at its +0x40, then calls FUN_004f6480(request,
DAT_007a2858 + 0x116, 0x1a5 - DAT_007a285c, -1, 5, 0). The two callees are
stubbed and recorded; memset runs.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
LIMIT = 8000

FUNC = 0x0049A950
BUTTON_CEL = 0x00454600
DRAW_CEL = 0x004F6480
G_FRAME = 0x007BF030
G_X = 0x007A2858
G_Y = 0x007A285C

STATE = {}
CALLS = []


def on_cel(e):
    CALLS.append(("cel",))
    return STATE["cel"]


def on_draw(e):
    req = e.arg(0)
    words = tuple(e.r32(req + 4 * i) for i in range(18))
    CALLS.append(("draw", words, e.arg(1), e.arg(2), e.arg(3), e.arg(4), e.arg(5)))
    return 0


def setup(machine):
    machine.hook(BUTTON_CEL, on_cel, 0)
    machine.hook(DRAW_CEL, on_draw, 6)


def run_case(machine, case):
    CALLS.clear()
    machine.w32(G_FRAME, case["flag"])
    machine.w32(G_X, case["x"])
    machine.w32(G_Y, case["y"])
    STATE["cel"] = case["cel"]
    machine.call(FUNC, limit=LIMIT, require_return=True)
    return list(CALLS)


def model(case, base=10, dx=0x116, bottom=0x1A5):
    words = [0] * 18
    words[0] = base + (1 if case["flag"] != 0 else 0)
    words[0x34 // 4] = case["cel"]
    x = (case["x"] + dx) & 0xFFFFFFFF
    y = (bottom - case["y"]) & 0xFFFFFFFF
    return [("cel",), ("draw", tuple(words), x, y, 0xFFFFFFFF, 5, 0)]


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "base_9":
        return model(case, base=9)
    if name == "dx_115":
        return model(case, dx=0x115)
    if name == "bottom_1a4":
        return model(case, bottom=0x1A4)
    if name == "cel_at_30":
        calls = model(case)
        w = list(calls[1][1])
        w[0x34 // 4] = 0
        w[0x30 // 4] = case["cel"]
        d = calls[1]
        calls[1] = (d[0], tuple(w)) + d[2:]
        return calls
    raise ValueError(name)


MUTATIONS = {
    "base_9": "frame 9 or 10",
    "dx_115": "x at DAT_007a2858 + 0x115",
    "bottom_1a4": "y at 0x1a4 - DAT_007a285c",
    "cel_at_30": "FUN_00454600 stored at request +0x30",
}

FIXED_CASES = [
    {"flag": 0, "x": 0, "y": 0, "cel": 0x1234},
    {"flag": 1, "x": 0x50, "y": 0x30, "cel": 0x5678},
    {"flag": 0xFFFFFFFF, "x": 0xFFFFFFF0, "y": 0x200, "cel": 0},
]


def make_case(rng):
    return {"flag": rng.choice([0, 1, rng.randrange(1 << 32)]), "x": rng.randrange(1 << 32),
            "y": rng.randrange(1 << 32), "cel": rng.randrange(1 << 32)}


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", default=os.environ.get("D2_GAME_EXE", ""))
    ap.add_argument("--count", type=int, default=30)
    ap.add_argument("--seed", type=int, default=624)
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
    print(f"PASS: party_close_button_draw ({len(cases)} cases, {len(MUTATIONS)} mutants)")


if __name__ == "__main__":
    main()
