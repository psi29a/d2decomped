# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_005952c0 (tower_quest_alert) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python tower_quest_alert.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_005952c0

FUN_005952c0 (0x005952c0..0x00595311, 82 bytes) takes the quest record in
ECX, the npc class in EDX, and three stack words (ret 0xc) of which the
first is a player unit. The player id is the dword at unit +0xc, or -1 for
a null unit. The record data (+0x18) holds a word count at +0x64 (read with MOVZX) and
player ids from +0x34. It returns 1 when the id is found and the npc class
is neither 0x9b nor 0x93, else 0.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
LIMIT = 2000
SEED = 596
NAME = "tower_quest_alert"

FUNC = 0x005952C0


def setup(machine):
    pass


def run_case(machine, case):
    rec = machine.alloc(0x20)
    data = machine.alloc(0x80)
    machine.w32(rec + 0x18, data)
    machine.mu.mem_write(data + 0x64, (case["count"] & 0xFFFF).to_bytes(2, "little"))
    for i, v in enumerate(case["ids"]):
        machine.w32(data + 0x34 + 4 * i, v)
    unit = 0
    if not case["null_unit"]:
        unit = machine.alloc(0x10)
        machine.w32(unit + 0x0C, case["pid"])
    return machine.call(FUNC, unit, 0, 0, ecx=rec, edx=case["npc"], limit=LIMIT, require_return=True)


def model(case, skip=(0x9B, 0x93), null_id=0xFFFFFFFF):
    pid = null_id if case["null_unit"] else case["pid"]
    count = case["count"] & 0xFFFF
    for i in range(count):
        if case["ids"][i] == pid:
            return 0 if case["npc"] in skip else 1
    return 0


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "skip_9a":
        return model(case, skip=(0x9A, 0x93))
    if name == "only_9b":
        return model(case, skip=(0x9B,))
    if name == "null_id_0":
        return model(case, null_id=0)
    if name == "inverted":
        return 1 - model(case)
    raise ValueError(name)


MUTATIONS = {
    "skip_9a": "npc 0x9a excluded instead of 0x9b",
    "only_9b": "npc 0x93 not excluded",
    "null_id_0": "null unit searched as id 0 instead of -1",
    "inverted": "answer inverted",
}

FIXED_CASES = [
    {"null_unit": False, "pid": 5, "npc": 0x94, "count": 3, "ids": [1, 5, 7, 9]},
    {"null_unit": False, "pid": 5, "npc": 0x9B, "count": 3, "ids": [1, 5, 7, 9]},
    {"null_unit": False, "pid": 5, "npc": 0x93, "count": 3, "ids": [1, 5, 7, 9]},
    {"null_unit": False, "pid": 6, "npc": 0x94, "count": 3, "ids": [1, 5, 7, 9]},
    {"null_unit": True, "pid": 0, "npc": 0x94, "count": 2, "ids": [0xFFFFFFFF, 1, 2, 3]},
    {"null_unit": True, "pid": 0, "npc": 0x94, "count": 2, "ids": [0, 1, 2, 3]},
    {"null_unit": False, "pid": 5, "npc": 0x94, "count": 0, "ids": [5, 5, 5, 5]},
    {"null_unit": False, "pid": 5, "npc": 0x94, "count": 1, "ids": [5, 5, 5, 5]},
    {"null_unit": False, "pid": 9, "npc": 0x9A, "count": 4, "ids": [1, 2, 3, 9]},
]


def make_case(rng):
    ids = [rng.choice([0, 1, 5, 0xFFFFFFFF]) for _ in range(4)]
    return {"null_unit": rng.random() < 0.25, "pid": rng.choice([0, 1, 5, 0xFFFFFFFF]),
            "npc": rng.choice([0x93, 0x94, 0x9A, 0x9B, 0x9C]), "count": rng.choice([0, 1, 2, 3, 4]), "ids": ids}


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
            if not any(mutated_predict(mname, c) != a for c, a in zip(cases, results, strict=True)):
                fails.append(f"mutant escaped: {mname} ({desc})")

    if fails:
        for line in fails:
            print("FAIL:", line)
        raise SystemExit(1)
    print(f"PASS: {NAME} ({len(cases)} cases, {len(MUTATIONS)} mutants)")


if __name__ == "__main__":
    main()
