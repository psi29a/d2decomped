# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00454a70 (hover_lines_draw) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python hover_lines_draw.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_00454a70

FUN_00454a70 (0x00454a70..0x00454ace, 95 bytes) draws the hovered
monster's lines. It returns when the hovered unit (FUN_00467a10) is null or
its type [unit] is not 1. Otherwise it draws the line at 0x7a2f30 in colour
6 at y = text height (FUN_00501a40) + 0x27 with FUN_004549f0(6, y, line) and
EBX 0x7a2d30; when the word at 0x7a2d30 or the word at 0x7a2f38 is nonzero,
y moves down by the text height again; then it draws the line at 0x7a2c78
the same way with EBX 0x7a2a78. The callees are stubbed and recorded.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_EBX

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
LIMIT = 4000

FUNC = 0x00454A70
HOVERED = 0x00467A10
TEXT_HEIGHT = 0x00501A40
DRAW_LINE = 0x004549F0
W_A = 0x007A2D30
W_B = 0x007A2F38
LINE_A = 0x007A2F30
LINE_B = 0x007A2C78

STATE = {}
CALLS = []


def on_hovered(e):
    CALLS.append(("hovered",))
    return 0 if STATE["null"] else STATE["unit"]


def on_height(e):
    CALLS.append(("height",))
    return STATE["h"]


def on_draw(e):
    CALLS.append(("draw", e.mu.reg_read(UC_X86_REG_EBX), e.arg(0), e.arg(1), e.arg(2)))
    return 0


def setup(machine):
    machine.hook(HOVERED, on_hovered, 0)
    machine.hook(TEXT_HEIGHT, on_height, 0)
    machine.hook(DRAW_LINE, on_draw, 3)


def run_case(machine, case):
    CALLS.clear()
    unit = machine.alloc(0x10)
    machine.w32(unit, case["utype"])
    STATE["unit"] = unit
    STATE["null"] = case["null"]
    STATE["h"] = case["h"]
    machine.mu.mem_write(W_A, (case["wa"] & 0xFFFF).to_bytes(2, "little"))
    machine.mu.mem_write(W_B, (case["wb"] & 0xFFFF).to_bytes(2, "little"))
    machine.w32(LINE_A, case["la"])
    machine.w32(LINE_B, case["lb"])
    machine.call(FUNC, limit=LIMIT, require_return=True)
    return list(CALLS)


def model(case, monster=1, off=0x27, colour=6):
    calls = [("hovered",)]
    if case["null"] or case["utype"] != monster:
        return calls
    calls.append(("height",))
    y = (case["h"] + off) & 0xFFFFFFFF
    calls.append(("draw", W_A, colour, y, case["la"]))
    if case["wa"] != 0 or case["wb"] != 0:
        calls.append(("height",))
        y = (y + case["h"]) & 0xFFFFFFFF
    calls.append(("draw", 0x7A2A78, colour, y, case["lb"]))
    return calls


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "type_2":
        return model(case, monster=2)
    if name == "off_26":
        return model(case, off=0x26)
    if name == "always_lower":
        calls = model(case)
        if not case["null"] and case["utype"] == 1 and case["wa"] == 0 and case["wb"] == 0:
            y = (case["h"] + 0x27 + case["h"]) & 0xFFFFFFFF
            calls.insert(3, ("height",))
            calls[-1] = ("draw", 0x7A2A78, 6, y, case["lb"])
        return calls
    if name == "second_ebx_a":
        calls = model(case)
        if calls and calls[-1][0] == "draw":
            d = calls[-1]
            calls[-1] = ("draw", W_A, d[2], d[3], d[4])
        return calls
    raise ValueError(name)


MUTATIONS = {
    "type_2": "unit type 2 treated as a monster",
    "off_26": "first line at text height + 0x26",
    "always_lower": "second line always one row lower",
    "second_ebx_a": "second line drawn with EBX 0x7a2d30",
}

FIXED_CASES = [
    {"null": False, "utype": 1, "h": 12, "wa": 0, "wb": 0, "la": 0x111, "lb": 0x222},
    {"null": False, "utype": 1, "h": 12, "wa": 1, "wb": 0, "la": 0x111, "lb": 0x222},
    {"null": False, "utype": 1, "h": 14, "wa": 0, "wb": 7, "la": 0x333, "lb": 0x444},
    {"null": False, "utype": 2, "h": 12, "wa": 1, "wb": 1, "la": 1, "lb": 2},
    {"null": True, "utype": 1, "h": 12, "wa": 1, "wb": 1, "la": 1, "lb": 2},
    {"null": False, "utype": 1, "h": 0xFFFFFFF0, "wa": 0x8000, "wb": 0, "la": 5, "lb": 6},
]


def make_case(rng):
    return {"null": rng.randrange(6) == 0, "utype": rng.choice([0, 1, 1, 1, 2]),
            "h": rng.randrange(1 << 32), "wa": rng.choice([0, 0, 1, rng.randrange(1 << 16)]),
            "wb": rng.choice([0, 0, 1, rng.randrange(1 << 16)]),
            "la": rng.randrange(1 << 32), "lb": rng.randrange(1 << 32)}


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", default=os.environ.get("D2_GAME_EXE", ""))
    ap.add_argument("--count", type=int, default=30)
    ap.add_argument("--seed", type=int, default=621)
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
    print(f"PASS: hover_lines_draw ({len(cases)} cases, {len(MUTATIONS)} mutants)")


if __name__ == "__main__":
    main()
