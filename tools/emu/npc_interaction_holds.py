# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00573140 (npc_interaction_holds) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python npc_interaction_holds.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_00573140

FUN_00573140 (0x00573140..0x0057317e, 63 bytes) is fastcall with a unit in
ECX and an id in EDX. It returns 0 when the unit is null, its type dword at
+0 is not 1, its data pointer at +0x14 is null, or the list pointer at data
+0x30 is null. Otherwise it walks the list whose head is at [data + 0x30]
through the next pointer at node +8, looking for a node whose dword at +0 is
EDX. When none matches it returns 1; when one matches it returns 1 if the
node's dword at +4 is >= 1 (signed), else 0.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
LIMIT = 4000

FUNC = 0x00573140


def run_case(machine, case):
    nodes = [machine.alloc(0x10) for _ in case["nodes"]]
    for i, n in enumerate(nodes):
        machine.w32(n, case["nodes"][i][0])
        machine.w32(n + 4, case["nodes"][i][1] & 0xFFFFFFFF)
        machine.w32(n + 8, nodes[i + 1] if i + 1 < len(nodes) else 0)
    head = machine.alloc(4)
    machine.w32(head, nodes[0] if nodes else 0)
    data = machine.alloc(0x40)
    machine.w32(data + 0x30, 0 if case["null_head"] else head)
    unit = machine.alloc(0x20)
    machine.w32(unit, case["type"])
    machine.w32(unit + 0x14, 0 if case["null_data"] else data)
    eax = machine.call(FUNC, ecx=0 if case["null_unit"] else unit, edx=case["id"],
                       limit=LIMIT, require_return=True)
    return eax


def model(case, missing=1, threshold=1, type_test=1, first_only=False):
    if case["null_unit"] or case["type"] != type_test or case["null_data"] or case["null_head"]:
        return 0
    nodes = case["nodes"][:1] if first_only else case["nodes"]
    for nid, val in nodes:
        if nid == case["id"]:
            v = val - (1 << 32) if val & 0x80000000 else val
            return 1 if v >= threshold else 0
    return missing


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "missing_zero":
        return model(case, missing=0)
    if name == "threshold_two":
        return model(case, threshold=2)
    if name == "type_zero":
        return model(case, type_test=0)
    if name == "first_only":
        return model(case, first_only=True)
    raise ValueError(name)


MUTATIONS = {
    "missing_zero": "id not in the list returns 0",
    "threshold_two": "matched node needs +4 >= 2",
    "type_zero": "unit type 0 accepted",
    "first_only": "next node at +8 not followed",
}

FIXED_CASES = [
    {"null_unit": True, "type": 1, "null_data": False, "null_head": False, "id": 3, "nodes": [[3, 1]]},
    {"null_unit": False, "type": 0, "null_data": False, "null_head": False, "id": 3, "nodes": [[3, 1]]},
    {"null_unit": False, "type": 1, "null_data": True, "null_head": False, "id": 3, "nodes": [[3, 1]]},
    {"null_unit": False, "type": 1, "null_data": False, "null_head": True, "id": 3, "nodes": [[3, 1]]},
    {"null_unit": False, "type": 1, "null_data": False, "null_head": False, "id": 3, "nodes": []},
    {"null_unit": False, "type": 1, "null_data": False, "null_head": False, "id": 3, "nodes": [[1, 0], [3, 0]]},
    {"null_unit": False, "type": 1, "null_data": False, "null_head": False, "id": 3, "nodes": [[1, 5], [3, 1]]},
    {"null_unit": False, "type": 1, "null_data": False, "null_head": False, "id": 3, "nodes": [[3, 0xFFFFFFFF]]},
    {"null_unit": False, "type": 1, "null_data": False, "null_head": False, "id": 3, "nodes": [[4, 0], [5, 0]]},
    {"null_unit": False, "type": 1, "null_data": False, "null_head": False, "id": 3, "nodes": [[3, 2]]},
]


def make_case(rng):
    n = rng.randrange(0, 5)
    return {"null_unit": rng.random() < 0.1, "type": rng.choice([1, 1, 1, 0, 2]),
            "null_data": rng.random() < 0.1, "null_head": rng.random() < 0.1,
            "id": rng.randrange(0, 4),
            "nodes": [[rng.randrange(0, 4), rng.choice([0, 1, 2, 0xFFFFFFFF])] for _ in range(n)]}

def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", default=os.environ.get("D2_GAME_EXE", ""))
    ap.add_argument("--count", type=int, default=30)
    ap.add_argument("--seed", type=int, default=553)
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
    print(f"PASS: npc_interaction_holds ({len(cases)} cases, {len(MUTATIONS)} mutants)")


if __name__ == "__main__":
    main()
