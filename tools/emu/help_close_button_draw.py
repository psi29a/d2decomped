# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00494e40 (help_close_button_draw) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python help_close_button_draw.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_00494e40

FUN_00494e40 (0x00494e40..0x00494eab, 108 bytes) draws the help screen's
close button. It zeroes a 0x48-byte cel with FUN_00681ef0, sets +0x34 to
FUN_00454600(), +0x40 to 0 and +0 to 10, or 11 when DAT_007beefc is
nonzero, then draws it with FUN_004f6480(cel, x, 0x38, -1, 5, 0), where x
is 0x2ad when FUN_004f5160() is 2 and 0x20d otherwise. The memset, the
cel getter, the resolution getter and the draw are stubbed and recorded.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
LIMIT = 4000
SEED = 657
NAME = "help_close_button_draw"

FUNC = 0x00494E40
MEMSET = 0x00681EF0
CEL_GET = 0x00454600
RESOLUTION = 0x004F5160
DRAW = 0x004F6480
FLAG = 0x007BEEFC

CALLS = []
STATE = {}


def on_memset(e):
    dst, val, n = e.arg(0), e.arg(1), e.arg(2)
    e.mu.mem_write(dst, bytes([val & 0xFF]) * n)
    CALLS.append(("memset", n, val))
    return dst


def on_cel(e):
    CALLS.append(("cel",))
    return STATE["cel"]


def on_resolution(e):
    CALLS.append(("resolution",))
    return STATE["res"]


def on_draw(e):
    cel = e.arg(0)
    CALLS.append(("draw", e.r32(cel), e.r32(cel + 0x34), e.r32(cel + 0x40),
                  e.arg(1), e.arg(2), e.arg(3), e.arg(4), e.arg(5)))
    return 0


def setup(machine):
    machine.hook(MEMSET, on_memset, 0)
    machine.hook(CEL_GET, on_cel, 0)
    machine.hook(RESOLUTION, on_resolution, 0)
    machine.hook(DRAW, on_draw, 6)


def run_case(machine, case):
    CALLS.clear()
    STATE.update(case)
    machine.w32(FLAG, case["flag"])
    machine.call(FUNC, limit=LIMIT, require_return=True)
    return list(CALLS)


def model(case, large_x=0x2AD, small_x=0x20D, y=0x38, base=10):
    x = large_x if case["res"] == 2 else small_x
    kind = base + (1 if case["flag"] != 0 else 0)
    return [("memset", 0x48, 0), ("cel",), ("resolution",),
            ("draw", kind, case["cel"], 0, x, y, 0xFFFFFFFF, 5, 0)]


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "large_x_2ae":
        return model(case, large_x=0x2AE)
    if name == "small_x_20e":
        return model(case, small_x=0x20E)
    if name == "y_39":
        return model(case, y=0x39)
    if name == "base_9":
        return model(case, base=9)
    raise ValueError(name)


MUTATIONS = {
    "large_x_2ae": "800x600 close button drawn at x 0x2ae",
    "small_x_20e": "640x480 close button drawn at x 0x20e",
    "y_39": "close button drawn at y 0x39",
    "base_9": "cel kind 9 instead of 10",
}

FIXED_CASES = [
    {"flag": 0, "res": 2, "cel": 0x12345678},
    {"flag": 1, "res": 2, "cel": 0},
    {"flag": 0, "res": 0, "cel": 0xFFFFFFFF},
    {"flag": 0xFFFFFFFF, "res": 1, "cel": 7},
    {"flag": 0, "res": 3, "cel": 9},
]


def make_case(rng):
    return {"flag": rng.choice([0, 0, 1, rng.randrange(1 << 32)]),
            "res": rng.choice([0, 1, 2, 2, 3]), "cel": rng.randrange(1 << 32)}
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
            if not any(mutated_predict(mname, case) != actual
                       for case, actual in zip(cases, results, strict=True)):
                fails.append(f"mutant escaped: {mname} ({desc})")

    if fails:
        for line in fails:
            print("FAIL:", line)
        raise SystemExit(1)
    print(f"PASS: {NAME} ({len(cases)} cases, {len(MUTATIONS)} mutants)")


if __name__ == "__main__":
    main()
