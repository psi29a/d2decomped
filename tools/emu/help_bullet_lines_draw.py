# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00494620 (help_bullet_lines_draw) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python help_bullet_lines_draw.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_00494620

FUN_00494620 (0x00494620..0x00494676, 87 bytes) draws the help screen's eight
yellow bullets. It zeroes a 0x48-byte cel with FUN_00681ef0, sets its +0x34
to DAT_007beef4 and its +0x40 and +0 to 0, then draws it eight times with
FUN_004f6480(cel, 0x68, 0x49 + 0x14 * line, -1, 5, 0) for line 0..7. The
memset and the draw are stubbed and recorded.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
LIMIT = 4000

FUNC = 0x00494620
MEMSET = 0x00681EF0
DRAW = 0x004F6480
BULLET = 0x007BEEF4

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


def setup(machine):
    machine.hook(MEMSET, on_memset, 0)
    machine.hook(DRAW, on_draw, 6)


def run_case(machine, case):
    CALLS.clear()
    machine.w32(BULLET, case["cel"])
    machine.call(FUNC, limit=LIMIT, require_return=True)
    return list(CALLS)


def model(case, lines=8, x=0x68, top=0x49, step=0x14):
    calls = [("memset", 0x48, 0)]
    for line in range(lines):
        calls.append(("draw", 0, case["cel"], 0, x, top + step * line, 0xFFFFFFFF, 5, 0))
    return calls


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "seven_lines":
        return model(case, lines=7)
    if name == "step_15":
        return model(case, step=0x15)
    if name == "x_69":
        return model(case, x=0x69)
    if name == "top_48":
        return model(case, top=0x48)
    raise ValueError(name)


MUTATIONS = {
    "seven_lines": "seven bullets drawn",
    "step_15": "line spacing 0x15",
    "x_69": "bullets drawn at x 0x69",
    "top_48": "first bullet at y 0x48",
}

FIXED_CASES = [
    {"cel": 0x12345678},
    {"cel": 0},
    {"cel": 0xFFFFFFFF},
]


def make_case(rng):
    return {"cel": rng.randrange(1 << 32)}


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", default=os.environ.get("D2_GAME_EXE", ""))
    ap.add_argument("--count", type=int, default=30)
    ap.add_argument("--seed", type=int, default=603)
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
    print(f"PASS: help_bullet_lines_draw ({len(cases)} cases, {len(MUTATIONS)} mutants)")


if __name__ == "__main__":
    main()
