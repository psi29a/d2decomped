# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00587fc0 (a5q2_cage_of) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python a5q2_cage_of.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_00587fc0

FUN_00587fc0 (0x00587fc0..0x00588003, 68 bytes) is fastcall: ECX the a5q2
quest record, EDX a prisoner unit (or null). It reads the quest data at
record +0x18 and looks for the unit's id (+0x0c, -1 when the unit is null)
in three cages of five dwords each, starting at data +0xb0 (cage stride
0x14). It returns the index of the first cage holding the id, or -1.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_EAX

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x00587FC0
LIMIT = 2000
M32 = 0xFFFFFFFF


def run_case(machine, case):
    data = machine.alloc(0x200)
    rec = machine.alloc(0x20)
    machine.w32(rec + 0x18, data)
    for cage in range(3):
        for slot in range(5):
            machine.w32(data + 0xB0 + cage * 0x14 + slot * 4, case["cages"][cage][slot])
    unit = 0
    if case["id"] is not None:
        unit = machine.alloc(0x10)
        machine.w32(unit + 0x0C, case["id"])
    machine.call(FUNC, ecx=rec, edx=unit, limit=LIMIT, require_return=True)
    eax = machine.mu.reg_read(UC_X86_REG_EAX)
    return eax - (1 << 32) if eax & 0x80000000 else eax


def model(case, cages=3, slots=5, miss=-1, null_key=M32):
    key = null_key if case["id"] is None else case["id"]
    for cage in range(cages):
        for slot in range(slots):
            if case["cages"][cage][slot] == key:
                return cage
    return miss


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "two_cages":
        return model(case, cages=2)
    if name == "four_slots":
        return model(case, slots=4)
    if name == "miss_zero":
        return model(case, miss=0)
    if name == "null_key_zero":
        return model(case, null_key=0)
    if name == "last_cage":
        key = M32 if case["id"] is None else case["id"]
        found = [c for c in range(3) if key in case["cages"][c]]
        return found[-1] if found else -1
    raise ValueError(name)


MUTATIONS = {
    "two_cages": "only two cages searched",
    "four_slots": "only four ids per cage searched",
    "miss_zero": "a missing id returns 0 instead of -1",
    "null_key_zero": "a null unit looks for id 0 instead of -1",
    "last_cage": "the last matching cage is returned instead of the first",
}

FIXED_CASES = [
    {"id": 7, "cages": [[1, 2, 3, 4, 7], [8, 9, 10, 11, 12], [13, 14, 15, 16, 17]]},
    {"id": 17, "cages": [[1, 2, 3, 4, 5], [8, 9, 10, 11, 12], [13, 14, 15, 16, 17]]},
    {"id": 12, "cages": [[1, 2, 3, 4, 5], [8, 9, 10, 11, 12], [13, 14, 15, 16, 17]]},
    {"id": 99, "cages": [[1, 2, 3, 4, 5], [8, 9, 10, 11, 12], [13, 14, 15, 16, 17]]},
    {"id": None, "cages": [[1, 2, 3, 4, 5], [8, 9, M32, 11, 12], [13, 14, 15, 16, 17]]},
    {"id": None, "cages": [[0, 2, 3, 4, 5], [8, 9, 10, 11, 12], [13, 14, 15, 16, 17]]},
    {"id": 5, "cages": [[1, 2, 3, 4, 0], [5, 9, 10, 11, 12], [5, 14, 15, 16, 17]]},
    {"id": 3, "cages": [[1, 2, 3, 4, 5], [8, 9, 10, 11, 3], [13, 14, 15, 16, 17]]},
]


def make_case(rng):
    pool = [rng.randrange(1, 6) for _ in range(15)]
    cages = [pool[i * 5:(i + 1) * 5] for i in range(3)]
    if rng.randrange(4) == 0:
        return {"id": None, "cages": cages}
    return {"id": rng.choice(pool + [42]), "cages": cages}


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", default=os.environ.get("D2_GAME_EXE", ""))
    ap.add_argument("--count", type=int, default=30)
    ap.add_argument("--seed", type=int, default=569)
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
    print(f"PASS: a5q2_cage_of ({len(cases)} cases, {len(MUTATIONS)} mutants)")


if __name__ == "__main__":
    main()
