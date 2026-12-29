# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00588830 (a5q2_cage_left) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python a5q2_cage_left.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_00588830

FUN_00588830 (0x00588830..0x00588870, 65 bytes) is fastcall: ECX the game,
EDX a prisoner unit. It looks up quest record 0x20 with FUN_00543640 and
returns 0 when the record is null or its +9 byte is 0. Otherwise it calls
FUN_00587fc0(record, unit) and returns 0 when that cage index is negative
(signed) or the dword at data (+0x18) + 0x114 + 4 * index is 0; else 1.
The callees are stubbed and recorded.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x00588830
GET_QUEST = 0x00543640
CAGE_OF = 0x00587FC0
LIMIT = 2000
M32 = 0xFFFFFFFF

STATE = {}
CALLS = []


def on_get(e):
    CALLS.append(("get", e.mu.reg_read(UC_X86_REG_EDX)))
    return STATE["rec"]


def on_cage(e):
    CALLS.append(("cage", e.mu.reg_read(UC_X86_REG_ECX), e.mu.reg_read(UC_X86_REG_EDX)))
    return STATE["index"] & M32


def run_case(machine, case):
    CALLS.clear()
    data = machine.alloc(0x140)
    rec = machine.alloc(0x20)
    machine.w32(rec + 0x18, data)
    machine.mu.mem_write(rec + 9, bytes([case["active"]]))
    for i, v in enumerate(case["slots"]):
        machine.w32(data + 0x114 + 4 * i, v)
    STATE["rec"] = 0 if case["null"] else rec
    STATE["index"] = case["index"]
    eax = machine.call(FUNC, ecx=case["game"], edx=case["unit"], limit=LIMIT, require_return=True)
    return rec, eax, list(CALLS)


def model(case, rec, quest=0x20, base=0x114, unsigned_index=False, yes=1):
    calls = [("get", quest)]
    if case["null"] or case["active"] == 0:
        return 0, calls
    calls.append(("cage", rec, case["unit"]))
    idx = case["index"]
    if not unsigned_index and idx < 0:
        return 0, calls
    slot = idx & M32
    if slot >= len(case["slots"]) or case["slots"][slot] == 0:
        return 0, calls
    return yes, calls


def predict(case):
    rec, _, _ = case["_run"]
    return model(case, rec)


def mutated_predict(name, case):
    rec, _, _ = case["_run"]
    if name == "quest_21":
        return model(case, rec, quest=0x21)
    if name == "zero_slot_true":
        ret, calls = model(case, rec)
        idx = case["index"]
        if ret == 0 and not case["null"] and case["active"] and idx >= 0 and case["slots"][idx] == 0:
            return 1, calls
        return ret, calls
    if name == "returns_2":
        return model(case, rec, yes=2)
    if name == "inactive_ignored":
        if not case["null"] and case["active"] == 0:
            return model(dict(case, active=1), rec)
        return model(case, rec)
    raise ValueError(name)


MUTATIONS = {
    "quest_21": "quest record 0x21 looked up",
    "zero_slot_true": "a zero cage flag still returns 1",
    "returns_2": "a cage left returns 2",
    "inactive_ignored": "a record whose +9 byte is 0 still checked",
}

FIXED_CASES = [
    {"null": False, "active": 1, "index": 0, "slots": [1, 0, 0], "game": 1, "unit": 0x5000},
    {"null": False, "active": 1, "index": 1, "slots": [1, 0, 0], "game": 1, "unit": 0x5000},
    {"null": False, "active": 1, "index": 2, "slots": [0, 0, 9], "game": 1, "unit": 0x5000},
    {"null": False, "active": 1, "index": -1, "slots": [1, 1, 1], "game": 1, "unit": 0x5000},
    {"null": True, "active": 1, "index": 0, "slots": [1, 1, 1], "game": 1, "unit": 0x5000},
    {"null": False, "active": 0, "index": 0, "slots": [1, 1, 1], "game": 1, "unit": 0x5000},
    {"null": False, "active": 1, "index": 1, "slots": [0, 7, 0], "game": 1, "unit": 0x6000},
]


def make_case(rng):
    return {
        "null": rng.randrange(6) == 0,
        "active": rng.choice([0, 1, 1, 1]),
        "index": rng.choice([-1, 0, 1, 2]),
        "slots": [rng.choice([0, 1, 5]) for _ in range(3)],
        "game": rng.randrange(1 << 32),
        "unit": rng.randrange(1 << 32),
    }


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", default=os.environ.get("D2_GAME_EXE", ""))
    ap.add_argument("--count", type=int, default=30)
    ap.add_argument("--seed", type=int, default=566)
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
    machine.hook(GET_QUEST, on_get, 0)
    machine.hook(CAGE_OF, on_cage, 0)
    results = []
    fails = []
    for idx, case in enumerate(cases):
        rec, eax, calls = run_case(machine, case)
        case["_run"] = (rec, eax, calls)
        actual = (eax, calls)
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
    print(f"PASS: a5q2_cage_left ({len(cases)} cases, {len(MUTATIONS)} mutants)")


if __name__ == "__main__":
    main()
