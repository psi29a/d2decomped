# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00595a00 (tower_tome_init) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python tower_tome_init.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_00595a00

FUN_00595a00 (0x00595a00..0x00595a44, 69 bytes): ECX a quest object whose
+0 is the game and +4 the unit. It looks up quest record 5 with
FUN_00543640. A null record goes to the assertion path, which these cases
do not take. When the record's +9 byte is 0 it calls FUN_00624690(unit, 3);
otherwise it returns without that call. The callees are stubbed and recorded.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x00595A00
GET_QUEST = 0x00543640
SET_MODE = 0x00624690
LIMIT = 2000

STATE = {}
CALLS = []


def on_get(e):
    CALLS.append(("get", e.mu.reg_read(UC_X86_REG_ECX), e.mu.reg_read(UC_X86_REG_EDX)))
    return STATE["rec"]


def on_mode(e):
    CALLS.append(("mode", e.arg(0), e.arg(1)))
    return 0


def run_case(machine, case):
    CALLS.clear()
    rec = machine.alloc(0x20)
    machine.mu.mem_write(rec + 9, bytes([case["active"]]))
    STATE["rec"] = rec
    obj = machine.alloc(0x10)
    machine.w32(obj, case["game"])
    machine.w32(obj + 4, case["unit"])
    machine.call(FUNC, ecx=obj, limit=LIMIT, require_return=True)
    return list(CALLS)


def model(case, quest=5, mode=3, invert=False):
    calls = [("get", case["game"], quest)]
    active = case["active"] != 0
    if invert:
        active = not active
    if not active:
        calls.append(("mode", case["unit"], mode))
    return calls


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "quest_4":
        return model(case, quest=4)
    if name == "mode_2":
        return model(case, mode=2)
    if name == "active_inverted":
        return model(case, invert=True)
    if name == "always_mode":
        return model(dict(case, active=0))
    raise ValueError(name)


MUTATIONS = {
    "quest_4": "quest record 4 looked up",
    "mode_2": "mode 2 set instead of 3",
    "active_inverted": "mode set when the record's +9 byte is nonzero",
    "always_mode": "mode set whatever the record's +9 byte",
}

FIXED_CASES = [
    {"active": 0, "game": 0x1000, "unit": 0x2000},
    {"active": 1, "game": 0x1000, "unit": 0x2000},
    {"active": 2, "game": 0x3000, "unit": 0x4000},
]


def make_case(rng):
    return {"active": rng.choice([0, 1, 2]), "game": rng.randrange(1 << 32), "unit": rng.randrange(1 << 32)}


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", default=os.environ.get("D2_GAME_EXE", ""))
    ap.add_argument("--count", type=int, default=30)
    ap.add_argument("--seed", type=int, default=571)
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
    machine.hook(SET_MODE, on_mode, 2)
    results = []
    fails = []
    for idx, case in enumerate(cases):
        actual = run_case(machine, case)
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
    print(f"PASS: tower_tome_init ({len(cases)} cases, {len(MUTATIONS)} mutants)")


if __name__ == "__main__":
    main()
