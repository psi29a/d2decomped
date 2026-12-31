# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_004a2900 (quest_log_button_row) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python quest_log_button_row.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_004a2900

FUN_004a2900 (0x004a2900..0x004a2963, 100 bytes) picks the quest log
button's row, ESI the panel mode. When panel 6 is open (FUN_004538d0(6)) and
panel 2 is closed, the row is 1 when ESI is 2 and FUN_004f5160() is 2, 3
when ESI is 2 otherwise, and otherwise 0 when FUN_004f5160() is 2 and 2
otherwise. Otherwise the row is, when ESI is 2, 1 if FUN_004f5160() is 2 or
panel 2 is open (FUN_004538d0(2)), else 3; and when ESI is not 2, 0 when
FUN_004f5160() is 2 and 2 otherwise. The callees are stubbed and recorded.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
LIMIT = 4000

FUNC = 0x004A2900
PANEL_OPEN = 0x004538D0
UI_MODE = 0x004F5160

STATE = {}
CALLS = []


def on_panel(e):
    from unicorn.x86_const import UC_X86_REG_ECX
    p = e.mu.reg_read(UC_X86_REG_ECX)
    CALLS.append(("panel", p))
    return STATE["p6"] if p == 6 else STATE["p2"]


def on_mode(e):
    CALLS.append(("mode",))
    return STATE["mode"]


def setup(machine):
    machine.hook(PANEL_OPEN, on_panel, 0)
    machine.hook(UI_MODE, on_mode, 0)


def run_case(machine, case):
    CALLS.clear()
    STATE["p6"] = case["p6"]
    STATE["p2"] = case["p2"]
    STATE["mode"] = case["mode"]
    eax = machine.call(FUNC, limit=LIMIT, require_return=True, regs={"esi": case["esi"]})
    return eax, list(CALLS)


def other(mode):
    return 0 if mode == 2 else 2


def model(case, two=2):
    calls = [("panel", 6)]
    esi = case["esi"]
    if case["p6"] != 0:
        calls.append(("panel", 2))
        if case["p2"] == 0:
            calls.append(("mode",))
            if esi != two:
                return other(case["mode"]), calls
            return (1 if case["mode"] == 2 else 3), calls
    calls.append(("mode",))
    if esi != two:
        return other(case["mode"]), calls
    if case["mode"] == 2:
        return 1, calls
    calls.append(("panel", 2))
    return (1 if case["p2"] != 0 else 3), calls


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "esi_3":
        return model(case, two=3)
    if name == "rows_swapped":
        eax, calls = model(case)
        return {1: 3, 3: 1}.get(eax, eax), calls
    if name == "other_1":
        eax, calls = model(case)
        return (1 if eax == 2 else eax), calls
    if name == "p2_ignored_first":
        c = dict(case)
        if case["p6"] != 0 and case["p2"] != 0:
            c["p2"] = 0
            eax, calls = model(c)
            calls = [x for x in calls]
            return eax, calls
        return model(case)
    raise ValueError(name)


MUTATIONS = {
    "esi_3": "ESI compared with 3",
    "rows_swapped": "rows 1 and 3 swapped",
    "other_1": "row 2 returned as 1",
    "p2_ignored_first": "panel 2 open ignored on the first path",
}

FIXED_CASES = [
    {"p6": 1, "p2": 0, "mode": 2, "esi": 2},
    {"p6": 1, "p2": 0, "mode": 1, "esi": 2},
    {"p6": 1, "p2": 0, "mode": 2, "esi": 3},
    {"p6": 1, "p2": 0, "mode": 1, "esi": 3},
    {"p6": 1, "p2": 1, "mode": 1, "esi": 2},
    {"p6": 0, "p2": 0, "mode": 1, "esi": 2},
    {"p6": 0, "p2": 1, "mode": 1, "esi": 2},
    {"p6": 0, "p2": 0, "mode": 2, "esi": 2},
    {"p6": 0, "p2": 0, "mode": 2, "esi": 0},
]


def make_case(rng):
    return {"p6": rng.choice([0, 1, 1]), "p2": rng.choice([0, 0, 1]), "mode": rng.choice([0, 1, 2, 2, 3]),
            "esi": rng.choice([0, 1, 2, 2, 3])}


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", default=os.environ.get("D2_GAME_EXE", ""))
    ap.add_argument("--count", type=int, default=30)
    ap.add_argument("--seed", type=int, default=633)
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
    print(f"PASS: quest_log_button_row ({len(cases)} cases, {len(MUTATIONS)} mutants)")


if __name__ == "__main__":
    main()
