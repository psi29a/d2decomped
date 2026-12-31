# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_004554b0 (hover_monster_label) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python hover_monster_label.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_004554b0

FUN_004554b0 (0x004554b0..0x0045550c, 93 bytes) is hover_monster_label. It
does nothing when the label at 0x007a2f38 is empty (wide_length FUN_00526800)
or the hovered unit (FUN_00467a10) is null or not a monster (type dword 1).
Otherwise the colour is 0, or 4 when FUN_004ae360(unit) is nonzero, then 3
when FUN_004ae320(unit) is nonzero, and it draws the label with
FUN_004549f0(6, text height FUN_00501a40 + 0x27, colour) and EBX 0x007a2f38.
The callees are stubbed and recorded.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_EBX, UC_X86_REG_ECX

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
LIMIT = 4000

FUNC = 0x004554B0
WIDE_LENGTH = 0x00526800
HOVERED = 0x00467A10
TYPE_08 = 0x004AE360
TYPE_04 = 0x004AE320
TEXT_HEIGHT = 0x00501A40
DRAW_TEXT = 0x004549F0
LABEL = 0x007A2F38

STATE = {}
CALLS = []


def on_length(e):
    CALLS.append(("length", e.mu.reg_read(UC_X86_REG_ECX)))
    return STATE["len"]


def on_hovered(e):
    CALLS.append(("hovered",))
    return STATE["unit"]


def on_type08(e):
    CALLS.append(("type08", e.mu.reg_read(UC_X86_REG_ECX)))
    return STATE["t08"]


def on_type04(e):
    CALLS.append(("type04", e.mu.reg_read(UC_X86_REG_ECX)))
    return STATE["t04"]


def on_height(e):
    CALLS.append(("height",))
    return STATE["height"]


def on_draw(e):
    CALLS.append(("draw", e.mu.reg_read(UC_X86_REG_EBX), e.arg(0), e.arg(1), e.arg(2)))
    return 0


def setup(machine):
    machine.hook(WIDE_LENGTH, on_length, 0)
    machine.hook(HOVERED, on_hovered, 0)
    machine.hook(TYPE_08, on_type08, 0)
    machine.hook(TYPE_04, on_type04, 0)
    machine.hook(TEXT_HEIGHT, on_height, 0)
    machine.hook(DRAW_TEXT, on_draw, 3)


def run_case(machine, case):
    CALLS.clear()
    unit = machine.alloc(0x10)
    machine.w32(unit, case["kind"])
    STATE["len"] = case["len"]
    STATE["unit"] = 0 if case["null"] else unit
    STATE["t08"] = case["t08"]
    STATE["t04"] = case["t04"]
    STATE["height"] = case["height"]
    machine.call(FUNC, limit=LIMIT, require_return=True)
    case["_unit"] = unit
    return list(CALLS)


def model(case, unit, c08=4, c04=3, dy=0x27):
    calls = [("length", LABEL)]
    if case["len"] == 0:
        return calls
    calls.append(("hovered",))
    if case["null"] or case["kind"] != 1:
        return calls
    colour = 0
    calls.append(("type08", unit))
    if case["t08"] != 0:
        colour = c08
    calls.append(("type04", unit))
    if case["t04"] != 0:
        colour = c04
    calls.append(("height",))
    calls.append(("draw", LABEL, 6, (case["height"] + dy) & 0xFFFFFFFF, colour))
    return calls


def predict(case):
    return model(case, case["_unit"])


def mutated_predict(name, case):
    unit = case["_unit"]
    if name == "colours_swapped":
        return model(case, unit, c08=3, c04=4)
    if name == "dy_26":
        return model(case, unit, dy=0x26)
    if name == "kind_ignored":
        return model(dict(case, kind=1), unit)
    if name == "empty_drawn":
        return model(dict(case, len=case["len"] or 1), unit)
    raise ValueError(name)


MUTATIONS = {
    "colours_swapped": "colours 3 and 4 swapped",
    "dy_26": "label drawn at text height + 0x26",
    "kind_ignored": "a hovered unit that is not a monster labelled",
    "empty_drawn": "an empty label still drawn",
}

FIXED_CASES = [
    {"len": 5, "null": False, "kind": 1, "t08": 0, "t04": 0, "height": 12},
    {"len": 5, "null": False, "kind": 1, "t08": 1, "t04": 0, "height": 12},
    {"len": 5, "null": False, "kind": 1, "t08": 1, "t04": 1, "height": 12},
    {"len": 5, "null": False, "kind": 1, "t08": 0, "t04": 1, "height": 0xFFFFFFFF},
    {"len": 0, "null": False, "kind": 1, "t08": 1, "t04": 1, "height": 12},
    {"len": 5, "null": True, "kind": 1, "t08": 1, "t04": 1, "height": 12},
    {"len": 5, "null": False, "kind": 2, "t08": 1, "t04": 1, "height": 12},
]


def make_case(rng):
    return {"len": rng.choice([0, 1, 5]), "null": rng.randrange(6) == 0,
            "kind": rng.choice([1, 1, 1, 0, 2]), "t08": rng.choice([0, 1]),
            "t04": rng.choice([0, 1]), "height": rng.choice([0, 12, 0xFFFFFFFF, rng.randrange(1 << 32)])}


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", default=os.environ.get("D2_GAME_EXE", ""))
    ap.add_argument("--count", type=int, default=30)
    ap.add_argument("--seed", type=int, default=615)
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
    print(f"PASS: hover_monster_label ({len(cases)} cases, {len(MUTATIONS)} mutants)")


if __name__ == "__main__":
    main()
