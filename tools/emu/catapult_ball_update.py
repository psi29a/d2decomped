# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_004d3070 (catapult_ball_update) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python catapult_ball_update.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_004d3070

FUN_004d3070 (0x004d3070..0x004d30b5, 70 bytes): ECX the missile. It calls
FUN_004639d0(missile). When that returns null it tail-jumps to
FUN_004cd390(missile). When the returned unit's type dword is above 1
(unsigned) or FUN_00464820(unit) returns 0, it calls FUN_006505e0(missile,
unit) and FUN_00621310(missile). Otherwise it calls FUN_004d2d70(missile,
0, 0). The callees are stubbed and recorded.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x004D3070
GET_UNIT = 0x004639D0
FALLBACK = 0x004CD390
CHECK = 0x00464820
DROP = 0x004D2D70
FOLLOW = 0x006505E0
ADVANCE = 0x00621310
LIMIT = 2000

STATE = {}
CALLS = []


def ecx(e):
    return e.mu.reg_read(UC_X86_REG_ECX)


def on_get(e):
    CALLS.append(("get", ecx(e)))
    return STATE["unit"]


def on_fallback(e):
    CALLS.append(("fallback", ecx(e)))
    return 0


def on_check(e):
    CALLS.append(("check", ecx(e)))
    return STATE["check"]


def on_drop(e):
    CALLS.append(("drop", ecx(e), e.mu.reg_read(UC_X86_REG_EDX), e.arg(0)))
    return 0


def on_follow(e):
    CALLS.append(("follow", e.arg(0), e.arg(1)))
    return 0


def on_advance(e):
    CALLS.append(("advance", e.arg(0)))
    return 0


def run_case(machine, case):
    CALLS.clear()
    unit = 0
    if not case["null"]:
        unit = machine.alloc(0x10)
        machine.w32(unit, case["kind"])
    STATE["unit"] = unit
    STATE["check"] = case["check"]
    missile = machine.alloc(0x20)
    machine.call(FUNC, ecx=missile, limit=LIMIT, require_return=True)
    return missile, unit, list(CALLS)


def model(case, missile, unit, limit=1, follow_swapped=False):
    calls = [("get", missile)]
    if case["null"]:
        calls.append(("fallback", missile))
        return calls
    if case["kind"] > limit:
        other = True
    else:
        calls.append(("check", unit))
        other = case["check"] == 0
    if other:
        pair = (missile, unit) if not follow_swapped else (unit, missile)
        calls.append(("follow", pair[0], pair[1]))
        calls.append(("advance", missile))
    else:
        calls.append(("drop", missile, 0, 0))
    return calls


def predict(case):
    missile, unit, _ = case["_run"]
    return model(case, missile, unit)


def mutated_predict(name, case):
    missile, unit, _ = case["_run"]
    if name == "limit_2":
        return model(case, missile, unit, limit=2)
    if name == "follow_swapped":
        return model(case, missile, unit, follow_swapped=True)
    if name == "check_inverted":
        return model(dict(case, check=0 if case["check"] else 1), missile, unit)
    if name == "null_drops":
        if case["null"]:
            return [("get", missile), ("drop", missile, 0, 0)]
        return model(case, missile, unit)
    raise ValueError(name)


MUTATIONS = {
    "limit_2": "unit type 2 takes the check path",
    "follow_swapped": "FUN_006505e0 arguments swapped",
    "check_inverted": "FUN_00464820's zero result takes the drop path",
    "null_drops": "a null unit takes the drop path",
}

FIXED_CASES = [
    {"null": True, "kind": 0, "check": 1},
    {"null": False, "kind": 0, "check": 1},
    {"null": False, "kind": 1, "check": 1},
    {"null": False, "kind": 1, "check": 0},
    {"null": False, "kind": 2, "check": 1},
    {"null": False, "kind": 0xFFFFFFFF, "check": 1},
]


def make_case(rng):
    return {"null": rng.randrange(5) == 0, "kind": rng.choice([0, 1, 2, 3]), "check": rng.choice([0, 1])}


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", default=os.environ.get("D2_GAME_EXE", ""))
    ap.add_argument("--count", type=int, default=30)
    ap.add_argument("--seed", type=int, default=572)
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
    machine.hook(GET_UNIT, on_get, 0)
    machine.hook(FALLBACK, on_fallback, 0)
    machine.hook(CHECK, on_check, 0)
    machine.hook(DROP, on_drop, 1)
    machine.hook(FOLLOW, on_follow, 2)
    machine.hook(ADVANCE, on_advance, 1)
    results = []
    fails = []
    for idx, case in enumerate(cases):
        run = run_case(machine, case)
        case["_run"] = run
        actual = run[2]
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
    print(f"PASS: catapult_ball_update ({len(cases)} cases, {len(MUTATIONS)} mutants)")


if __name__ == "__main__":
    main()
