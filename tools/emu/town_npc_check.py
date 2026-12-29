# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_005e7350 (town_npc_check) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python town_npc_check.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_005e7350

FUN_005e7350 (0x005e7350..0x005e7390, 65 bytes) is fastcall: ECX kept, EDX
a unit. The class id is 0 unless the unit is non-null, its type dword is 1
and its +0x14 pointer is non-null, in which case it is the dword at that
pointer +0x30. It calls FUN_00572dc0 with ECX the class id. When that
returns nonzero it returns 0. Otherwise it calls FUN_005ddfc0 with ECX the
saved ECX, EDX the unit and stack arguments 0, 0, 0, and returns 1. The
callees are stubbed and recorded.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x005E7350
CLASS_CHECK = 0x00572DC0
WAIT = 0x005DDFC0
LIMIT = 2000

STATE = {}
CALLS = []


def on_class(e):
    CALLS.append(("class", e.mu.reg_read(UC_X86_REG_ECX)))
    return STATE["check"]


def on_wait(e):
    CALLS.append(("wait", e.mu.reg_read(UC_X86_REG_ECX), e.mu.reg_read(UC_X86_REG_EDX),
                  e.arg(0), e.arg(1), e.arg(2)))
    return 0


def run_case(machine, case):
    CALLS.clear()
    STATE["check"] = case["check"]
    unit = 0
    if not case["null"]:
        unit = machine.alloc(0x20)
        data = machine.alloc(0x40)
        machine.w32(unit, case["kind"])
        machine.w32(unit + 0x14, 0 if case["data_null"] else data)
        machine.w32(data + 0x30, case["cls"])
    eax = machine.call(FUNC, ecx=case["ecx"], edx=unit, limit=LIMIT, require_return=True)
    return unit, eax, list(CALLS)


def model(case, unit, want_kind=1, yes=1):
    cls = 0
    if not case["null"] and case["kind"] == want_kind and not case["data_null"]:
        cls = case["cls"]
    calls = [("class", cls)]
    if case["check"] != 0:
        return 0, calls
    calls.append(("wait", case["ecx"], unit, 0, 0, 0))
    return yes, calls


def predict(case):
    unit, _, _ = case["_run"]
    return model(case, unit)


def mutated_predict(name, case):
    unit, _, _ = case["_run"]
    if name == "kind_2":
        return model(case, unit, want_kind=2)
    if name == "returns_2":
        return model(case, unit, yes=2)
    if name == "check_inverted":
        flipped = dict(case, check=0 if case["check"] else 1)
        return model(flipped, unit)
    if name == "class_ignored":
        forced = dict(case, cls=0)
        return model(forced, unit)
    raise ValueError(name)


MUTATIONS = {
    "kind_2": "unit type 2 accepted instead of 1",
    "returns_2": "the waiting path returns 2",
    "check_inverted": "FUN_00572dc0's zero result treated as the failure",
    "class_ignored": "class id 0 passed to FUN_00572dc0",
}

FIXED_CASES = [
    {"null": False, "kind": 1, "data_null": False, "cls": 0x123, "check": 0, "ecx": 0x55},
    {"null": False, "kind": 1, "data_null": False, "cls": 0x123, "check": 1, "ecx": 0x55},
    {"null": True, "kind": 1, "data_null": False, "cls": 0x123, "check": 0, "ecx": 0x55},
    {"null": False, "kind": 2, "data_null": False, "cls": 0x123, "check": 0, "ecx": 0x66},
    {"null": False, "kind": 1, "data_null": True, "cls": 0x123, "check": 0, "ecx": 0x77},
    {"null": False, "kind": 0, "data_null": False, "cls": 0x321, "check": 0, "ecx": 0x88},
]


def make_case(rng):
    return {"null": rng.randrange(6) == 0, "kind": rng.choice([0, 1, 1, 2]),
            "data_null": rng.randrange(5) == 0, "cls": rng.randrange(1, 500),
            "check": rng.choice([0, 0, 1]), "ecx": rng.randrange(1 << 32)}


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", default=os.environ.get("D2_GAME_EXE", ""))
    ap.add_argument("--count", type=int, default=30)
    ap.add_argument("--seed", type=int, default=568)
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
    machine.hook(CLASS_CHECK, on_class, 0)
    machine.hook(WAIT, on_wait, 3)
    results = []
    fails = []
    for idx, case in enumerate(cases):
        run = run_case(machine, case)
        case["_run"] = run
        actual = (run[1], run[2])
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
    print(f"PASS: town_npc_check ({len(cases)} cases, {len(MUTATIONS)} mutants)")


if __name__ == "__main__":
    main()
