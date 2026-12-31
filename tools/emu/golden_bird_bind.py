# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_005bac70 (golden_bird_bind) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python golden_bird_bind.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_005bac70

FUN_005bac70 (0x005bac70..0x005baceb, 124 bytes) binds the Golden Bird quest
to a boss made in act 3: fastcall quest record ECX, boss unit EDX. It
answers 0 unless the record is open (byte +9 != 0) and its data (+0x18) has
the figurine due (byte +0xc != 0) and is armed (byte +1 == 1). It also
answers 0 when record 0x11 (FUN_00543640(game +4, 0x11)) exists and its data
byte +4 is set. Otherwise it binds the quest with FUN_005436b0(game +4,
unit, 0x12), sets record +0xc0 to the death callback 0x5bab60, clears data
+1, sets data +2 to 1, stores the unit's id (+0xc) or -1 for a null unit in
data +4, and answers 1. The callees are stubbed and recorded.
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
SEED = 687
NAME = "golden_bird_bind"

FUNC = 0x005BAC70
GET_RECORD = 0x00543640
BIND = 0x005436B0
DEATH = 0x005BAB60

STATE = {}
CALLS = []


def on_get(e):
    CALLS.append(("get", e.mu.reg_read(UC_X86_REG_ECX) == STATE["game"], e.mu.reg_read(UC_X86_REG_EDX)))
    return STATE["q11"]


def on_bind(e):
    CALLS.append(("bind", e.mu.reg_read(UC_X86_REG_ECX) == STATE["game"],
                  e.mu.reg_read(UC_X86_REG_EDX) == STATE["unit"], e.arg(0)))
    return 0


def setup(machine):
    machine.hook(GET_RECORD, on_get, 0)
    machine.hook(BIND, on_bind, 1)


def run_case(machine, case):
    CALLS.clear()
    record = machine.alloc(0x100)
    data = machine.alloc(0x20)
    game = machine.alloc(0x20)
    unit = machine.alloc(0x20) if case["unit"] else 0
    q11 = machine.alloc(0x20) if case["q11"] else 0
    q11data = machine.alloc(0x10)
    if unit:
        machine.w32(unit + 0xC, case["uid"])
    if q11:
        machine.w32(q11 + 0x18, q11data)
        machine.mu.mem_write(q11data + 4, bytes([case["q11flag"]]))
    machine.w32(record + 4, game)
    machine.w32(record + 0x18, data)
    machine.w32(record + 0xC0, 0xEEEEEEEE)
    machine.mu.mem_write(record + 9, bytes([case["open"]]))
    machine.mu.mem_write(data + 0xC, bytes([case["due"]]))
    machine.mu.mem_write(data + 1, bytes([case["armed"]]))
    machine.mu.mem_write(data + 2, bytes([0xEE]))
    machine.w32(data + 4, 0xEEEEEEEE)
    STATE.update(game=game, unit=unit, q11=q11)
    answer = machine.call(FUNC, ecx=record, edx=unit, limit=LIMIT, require_return=True)
    after = (machine.read(record + 9, 1)[0], ("death handler" if machine.r32(record + 0xC0) == DEATH else machine.r32(record + 0xC0)),
             tuple(machine.read(data + i, 1)[0] for i in (1, 2)), machine.r32(data + 4))
    return answer, after, list(CALLS)


def model(case, quest=0x11, armed_value=1, bind_quest=0x12):
    calls = []
    unchanged = (case["open"], 0xEEEEEEEE, (case["armed"], 0xEE), 0xEEEEEEEE)
    if case["open"] == 0 or case["due"] == 0 or case["armed"] != armed_value:
        return 0, unchanged, calls
    calls.append(("get", True, quest))
    if case["q11"] and case["q11flag"] != 0:
        return 0, unchanged, calls
    calls.append(("bind", True, True, bind_quest))
    bound = case["uid"] if case["unit"] else 0xFFFFFFFF
    return 1, (case["open"], "death handler", (0, 1), bound), calls


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "quest_0x12_checked":
        return model(case, quest=0x12)
    if name == "armed_any":
        altered = dict(case)
        if case["armed"] != 1:
            altered["armed"] = 1
        return model(altered)
    if name == "bind_quest_0x11":
        return model(case, bind_quest=0x11)
    if name == "null_unit_id_0":
        answer, after, calls = model(case)
        if answer == 1 and not case["unit"]:
            after = after[:3] + (0,)
        return answer, after, calls
    raise ValueError(name)


MUTATIONS = {
    "quest_0x12_checked": "record 0x12 looked up instead of 0x11",
    "armed_any": "data byte +1 not required to be 1",
    "bind_quest_0x11": "bound with quest 0x11 instead of 0x12",
    "null_unit_id_0": "null unit stored as id 0 instead of -1",
}

FIXED_CASES = [
    {"open": 1, "due": 1, "armed": 1, "q11": False, "q11flag": 0, "unit": True, "uid": 77},
    {"open": 1, "due": 1, "armed": 1, "q11": False, "q11flag": 0, "unit": False, "uid": 0},
    {"open": 1, "due": 1, "armed": 1, "q11": True, "q11flag": 0, "unit": True, "uid": 5},
    {"open": 1, "due": 1, "armed": 1, "q11": True, "q11flag": 1, "unit": True, "uid": 5},
    {"open": 0, "due": 1, "armed": 1, "q11": False, "q11flag": 0, "unit": True, "uid": 5},
    {"open": 1, "due": 0, "armed": 1, "q11": False, "q11flag": 0, "unit": True, "uid": 5},
    {"open": 1, "due": 1, "armed": 0, "q11": False, "q11flag": 0, "unit": True, "uid": 5},
    {"open": 1, "due": 1, "armed": 2, "q11": False, "q11flag": 0, "unit": False, "uid": 0},
    {"open": 1, "due": 2, "armed": 1, "q11": True, "q11flag": 2, "unit": False, "uid": 0},
]


def make_case(rng):
    return {"open": rng.choice([0, 1, 1, 1]), "due": rng.choice([0, 1, 1, 2]), "armed": rng.choice([0, 1, 1, 1, 2]),
            "q11": rng.random() < 0.5, "q11flag": rng.choice([0, 0, 1]), "unit": rng.random() < 0.7,
            "uid": rng.randrange(1 << 32)}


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
