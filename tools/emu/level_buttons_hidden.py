# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_004a6a00 (level_buttons_hidden) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python level_buttons_hidden.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_004a6a00

FUN_004a6a00 (0x004a6a00..0x004a6a65, 102 bytes) takes one stack word, the
panel state (ret 4), and answers in AL. It answers 1 when the state is 3
(both sides open), or UI flag FUN_004538d0(2) is set, or UI flag 0x16 (party)
is set together with UI flag 1 or UI flag 4; otherwise it answers UI flag
0xc (the store). Only AL is written.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
LIMIT = 2000
SEED = 641
NAME = "level_buttons_hidden"

FUNC = 0x004A6A00
UI_FLAGS = 0x007A27C0


def setup(machine):
    pass


def run_case(machine, case):
    for index in range(0x26):
        machine.w32(UI_FLAGS + 4 * index, 0)
    for index, value in case["flags"].items():
        machine.w32(UI_FLAGS + 4 * int(index), value)
    answer = machine.call(FUNC, case["state"], limit=LIMIT, require_return=True)
    return answer & 0xFF


def model(case, both=3, pair_a=1, pair_b=4, last=0xC):
    flags = {int(key): value for key, value in case["flags"].items()}

    def flag(index):
        return flags.get(index, 0) != 0

    if case["state"] == both:
        return 1
    if flag(2):
        return 1
    if flag(0x16) and (flag(pair_a) or flag(pair_b)):
        return 1
    return 1 if flag(last) else 0


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "both_is_2":
        return model(case, both=2)
    if name == "pair_b_is_2":
        return model(case, pair_b=2)
    if name == "last_is_4":
        return model(case, last=4)
    if name == "party_alone":
        flags = {int(key): value for key, value in case["flags"].items()}
        if case["state"] != 3 and not flags.get(2) and flags.get(0x16):
            return 1
        return model(case)
    raise ValueError(name)


MUTATIONS = {
    "both_is_2": "panel state 2 taken as both sides open",
    "pair_b_is_2": "party paired with UI 2 instead of UI 4",
    "last_is_4": "UI 4 answered instead of UI 0xc",
    "party_alone": "party flag alone answers 1",
}

FIXED_CASES = [
    {"state": 3, "flags": {}},
    {"state": 0, "flags": {"2": 1}},
    {"state": 1, "flags": {"22": 1, "1": 1}},
    {"state": 1, "flags": {"22": 1, "4": 1}},
    {"state": 1, "flags": {"22": 1}},
    {"state": 2, "flags": {"1": 1, "4": 1}},
    {"state": 0, "flags": {"12": 1}},
    {"state": 0, "flags": {"4": 1}},
    {"state": 0, "flags": {}},
    {"state": 4, "flags": {"22": 1, "1": 0, "4": 0, "12": 7}},
]


def make_case(rng):
    keys = [1, 2, 4, 0xC, 0x16]
    return {"state": rng.choice([0, 1, 2, 3, 3, 4, 0xFFFFFFFF]),
            "flags": {str(key): rng.choice([0, 0, 1, 5]) for key in keys}}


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
