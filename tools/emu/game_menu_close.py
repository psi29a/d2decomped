# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0047e200 (game_menu_close) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python game_menu_close.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_0047e200

FUN_0047e200 (0x0047e200..0x0047e254, 85 bytes) closes the game menu, ECX a
flag. When panel 9 is open (FUN_004538d0(9) nonzero) it calls
FUN_00455f20 with ECX 9, EDX 1 and stack 0. When the flag is nonzero it walks
the 38 panel slots of stride 0xc at 0x00713060 and, for each slot whose first
dword is nonzero, calls FUN_00455f20 with ECX the slot index, EDX 0 and stack
0. The callees are stubbed and recorded.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
LIMIT = 4000

FUNC = 0x0047E200
PANEL_OPEN = 0x004538D0
PANEL_SET = 0x00455F20
SLOTS = 0x00713060
COUNT = 38

STATE = {}
CALLS = []


def on_open(e):
    CALLS.append(("open", e.mu.reg_read(UC_X86_REG_ECX)))
    return STATE["menu"]


def on_set(e):
    CALLS.append(("set", e.mu.reg_read(UC_X86_REG_ECX), e.mu.reg_read(UC_X86_REG_EDX), e.arg(0)))
    return 0


def setup(machine):
    machine.hook(PANEL_OPEN, on_open, 0)
    machine.hook(PANEL_SET, on_set, 1)


def run_case(machine, case):
    CALLS.clear()
    STATE["menu"] = case["menu"]
    for i, v in enumerate(case["slots"]):
        machine.w32(SLOTS + 0xC * i, v)
    machine.call(FUNC, ecx=case["flag"], limit=LIMIT, require_return=True)
    return list(CALLS)


def model(case, count=COUNT, menu_panel=9, stride=0xC):
    calls = [("open", menu_panel)]
    if case["menu"] != 0:
        calls.append(("set", menu_panel, 1, 0))
    if case["flag"] != 0:
        for i in range(count):
            if case["slots"][i] != 0:
                calls.append(("set", i, 0, 0))
    return calls


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "count_37":
        return model(case, count=37)
    if name == "menu_panel_8":
        return model(case, menu_panel=8)
    if name == "flag_inverted":
        return model(dict(case, flag=0 if case["flag"] else 1))
    if name == "edx_one":
        return [(c[0], c[1], 1, c[3]) if c[0] == "set" and c[1] != 9 else c for c in model(case)]
    raise ValueError(name)


MUTATIONS = {
    "count_37": "only 37 panel slots walked",
    "menu_panel_8": "panel 8 tested instead of panel 9",
    "flag_inverted": "the slot walk done when the flag is zero",
    "edx_one": "slot panels set with EDX 1",
}

FIXED_CASES = [
    {"menu": 1, "flag": 1, "slots": [1] * 38},
    {"menu": 0, "flag": 0, "slots": [1] * 38},
    {"menu": 1, "flag": 0, "slots": [0] * 38},
    {"menu": 0, "flag": 1, "slots": [0] * 37 + [1]},
    {"menu": 0, "flag": 1, "slots": [1] + [0] * 37},
    {"menu": 2, "flag": 0xFFFFFFFF, "slots": [0, 0xFFFFFFFF] + [0] * 35 + [5]},
]


def make_case(rng):
    return {"menu": rng.choice([0, 1, 1, 2]), "flag": rng.choice([0, 1, 1, 0xFFFFFFFF]),
            "slots": [rng.choice([0, 0, 1, 0xFFFFFFFF]) for _ in range(38)]}


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", default=os.environ.get("D2_GAME_EXE", ""))
    ap.add_argument("--count", type=int, default=30)
    ap.add_argument("--seed", type=int, default=599)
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
    print(f"PASS: game_menu_close ({len(cases)} cases, {len(MUTATIONS)} mutants)")


if __name__ == "__main__":
    main()
