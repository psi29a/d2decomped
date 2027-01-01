# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00594740 (guid_list_remove) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python guid_list_remove.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_00594740

FUN_00594740 (0x00594740..0x005947d4, 149 bytes) removes a GUID from one of
two lists, EAX the list block, EDI the GUID, one stack word selects the
list (ret 4). A non-zero selector uses list B: count signed word +0x64,
entries at +0x34. A zero selector uses list A: count signed word +0x30,
entries at +0. It finds the first entry equal to EDI. When the entry is
not the last one, the last entry is moved into its place. The count is
decreased by 1 (16-bit) and it answers 1. When the GUID is absent or the
count is <= 0 it answers 0 and changes nothing. No callee.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
LIMIT = 4000
SEED = 739
NAME = "guid_list_remove"

FUNC = 0x00594740
MAXN = 8


class Rig:
    def __init__(self, machine):
        self.machine = machine
        self.block = machine.alloc(0x80)

    def reset(self, case):
        self.case = case


RIG = None


def setup(machine):
    global RIG
    RIG = Rig(machine)


def lists(case):
    return {"a": list(case["a"]), "b": list(case["b"])}


def run_case(machine, case):
    rig = RIG
    rig.reset(case)
    m = machine
    snapshot = lists(case)
    expected_input = (list(snapshot["a"]), list(snapshot["b"]))
    m.mu.mem_write(rig.block, bytes(0x80))
    for i, v in enumerate(case["a"]):
        m.w32(rig.block + 4 * i, v)
    for i, v in enumerate(case["b"]):
        m.w32(rig.block + 0x34 + 4 * i, v)
    m.mu.mem_write(rig.block + 0x30, (case["na"] & 0xFFFF).to_bytes(2, "little"))
    m.mu.mem_write(rig.block + 0x64, (case["nb"] & 0xFFFF).to_bytes(2, "little"))
    answer = m.call(FUNC, case["sel"], regs={"eax": rig.block, "edi": case["guid"]},
                    limit=LIMIT, require_return=True)
    a = [m.r32(rig.block + 4 * i) for i in range(MAXN)]
    b = [m.r32(rig.block + 0x34 + 4 * i) for i in range(MAXN)]
    na = int.from_bytes(m.read(rig.block + 0x30, 2), "little")
    nb = int.from_bytes(m.read(rig.block + 0x64, 2), "little")
    return answer, a, b, na, nb, expected_input == (list(case["a"]), list(case["b"]))


def signed16(v):
    v &= 0xFFFF
    return v - 0x10000 if v >= 0x8000 else v


def model(case, no_move=False, other_list=False):
    a = list(case["a"]) + [0] * (MAXN - len(case["a"]))
    b = list(case["b"]) + [0] * (MAXN - len(case["b"]))
    na, nb = case["na"] & 0xFFFF, case["nb"] & 0xFFFF
    use_b = (case["sel"] != 0) != other_list
    entries, count = (b, nb) if use_b else (a, na)
    answer = 0
    n = signed16(count)
    if n > 0:
        for i in range(n):
            if entries[i] == case["guid"]:
                if i != n - 1 and not no_move:
                    entries[i] = entries[n - 1]
                count = (count - 1) & 0xFFFF
                answer = 1
                break
    if use_b:
        nb = count
    else:
        na = count
    return answer, a, b, na, nb, True


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "last_not_moved":
        return model(case, no_move=True)
    if name == "lists_swapped":
        return model(case, other_list=True)
    if name == "count_kept":
        answer, a, b, na, nb, ok = model(case)
        if answer == 1:
            na, nb = case["na"] & 0xFFFF, case["nb"] & 0xFFFF
        return answer, a, b, na, nb, ok
    if name == "absent_answers_1":
        answer, a, b, na, nb, ok = model(case)
        return (1 if answer == 0 else answer), a, b, na, nb, ok
    raise ValueError(name)


MUTATIONS = {
    "last_not_moved": "removed entry not replaced by the last entry",
    "lists_swapped": "selector chooses the other list",
    "count_kept": "count not decreased after removal",
    "absent_answers_1": "absent GUID answers 1",
}

BASE = {"a": [11, 22, 33], "b": [44, 55, 66, 77], "na": 3, "nb": 4, "sel": 0, "guid": 22}

FIXED_CASES = [
    dict(BASE),
    dict(BASE, guid=33),
    dict(BASE, guid=99),
    dict(BASE, sel=1, guid=55),
    dict(BASE, sel=1, guid=77),
    dict(BASE, sel=1, guid=11),
    dict(BASE, na=0, guid=11),
    dict(BASE, sel=2, nb=0, guid=44),
    dict(BASE, na=1, guid=11),
    dict(BASE, sel=1, guid=44),
]


def make_case(rng):
    pool = [1, 2, 3, 4, 5]
    na, nb = rng.randrange(0, 6), rng.randrange(0, 6)
    return {"a": [rng.choice(pool) for _ in range(MAXN)], "b": [rng.choice(pool) for _ in range(MAXN)],
            "na": na, "nb": nb, "sel": rng.choice([0, 1, 2]), "guid": rng.choice(pool + [9])}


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
