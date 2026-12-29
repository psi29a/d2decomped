# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00478ee0 (pets_count_of_type) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python pets_count_of_type.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_00478ee0

FUN_00478ee0 (0x00478ee0..0x00478f15, 54 bytes) is fastcall with the owner
unit in ECX and a PetType row in EDX, and returns a count. The owner id is
0xffffffff when the owner is null, else the dword at owner +0xc. It walks the
client pet list from DAT_007bb5bc through the next pointer at node +0x30 and
counts the nodes whose dword at +4 equals EDX and whose dword at +0xc equals
the owner id.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
LIMIT = 4000

FUNC = 0x00478EE0
HEAD = 0x007BB5BC
NEXT = 0x30


def run_case(machine, case):
    nodes = [machine.alloc(0x40) for _ in case["nodes"]]
    for i, node in enumerate(nodes):
        machine.w32(node + 4, case["nodes"][i][0])
        machine.w32(node + 0x0C, case["nodes"][i][1])
        machine.w32(node + NEXT, nodes[i + 1] if i + 1 < len(nodes) else 0)
    machine.w32(HEAD, nodes[0] if nodes else 0)
    owner = 0
    if not case["null_owner"]:
        owner = machine.alloc(0x10)
        machine.w32(owner + 0x0C, case["owner_id"])
    eax = machine.call(FUNC, ecx=owner, edx=case["row"], limit=LIMIT, require_return=True)
    return eax


def model(case, null_id=0xFFFFFFFF, match_row=True, match_owner=True):
    oid = null_id if case["null_owner"] else case["owner_id"]
    n = 0
    for row, owner in case["nodes"]:
        if (row == case["row"] or not match_row) and (owner == oid or not match_owner):
            n += 1
    return n


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "null_owner_zero":
        return model(case, null_id=0)
    if name == "ignore_row":
        return model(case, match_row=False)
    if name == "ignore_owner":
        return model(case, match_owner=False)
    if name == "first_only":
        c = dict(case)
        c["nodes"] = case["nodes"][:1]
        return model(c)
    raise ValueError(name)


MUTATIONS = {
    "null_owner_zero": "null owner uses id 0 instead of -1",
    "ignore_row": "PetType row at node +4 not compared",
    "ignore_owner": "owner id at node +0xc not compared",
    "first_only": "next pointer at +0x30 not followed",
}

FIXED_CASES = [
    {"null_owner": False, "owner_id": 5, "row": 2, "nodes": []},
    {"null_owner": False, "owner_id": 5, "row": 2, "nodes": [[2, 5], [2, 6], [3, 5], [2, 5]]},
    {"null_owner": True, "owner_id": 0, "row": 2, "nodes": [[2, 0xFFFFFFFF], [2, 0], [2, 0xFFFFFFFF]]},
    {"null_owner": True, "owner_id": 0, "row": 1, "nodes": [[1, 0]]},
    {"null_owner": False, "owner_id": 0xFFFFFFFF, "row": 7, "nodes": [[7, 0xFFFFFFFF]]},
]


def make_case(rng):
    oid = rng.choice([0, 1, 5, 0xFFFFFFFF])
    row = rng.randrange(0, 4)
    n = rng.randrange(0, 7)
    nodes = [[rng.choice([row, row, rng.randrange(0, 4)]), rng.choice([oid, oid, 0xFFFFFFFF, rng.randrange(0, 7)])]
             for _ in range(n)]
    return {"null_owner": rng.random() < 0.3, "owner_id": oid, "row": row, "nodes": nodes}

def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", default=os.environ.get("D2_GAME_EXE", ""))
    ap.add_argument("--count", type=int, default=30)
    ap.add_argument("--seed", type=int, default=545)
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
    print(f"PASS: pets_count_of_type ({len(cases)} cases, {len(MUTATIONS)} mutants)")


if __name__ == "__main__":
    main()
