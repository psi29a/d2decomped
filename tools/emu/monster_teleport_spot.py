# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_005b3040 (monster_teleport_spot) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python monster_teleport_spot.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_005b3040

FUN_005b3040 (0x005b3040..0x005b308c, 77 bytes) is fastcall with ECX and EDX,
plus seven stack words (ret 0x1c). It builds a 0x28-byte request on the
stack: +0 ECX, +4 EDX, +8 stack word 1, +0xc stack word 4, +0x10 stack word
5, +0x14 zero, +0x18 stack word 2, +0x1c stack word 3, +0x20 stack word 6
and the word +0x24 stack word 7, then calls FUN_005b2a00 with ECX pointing
at the request and returns its answer.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
LIMIT = 2000
SEED = 586
NAME = "monster_teleport_spot"

FUNC = 0x005B3040
INNER = 0x005B2A00


class Rig:
    def __init__(self, machine):
        self.answer = 0
        self.seen = []
        machine.hook(INNER, self._inner, 0)

    def _inner(self, e):
        p = e.mu.reg_read(UC_X86_REG_ECX)
        words = [e.r32(p + 4 * i) for i in range(9)]
        words.append(e.r16(p + 0x24))
        self.seen.append(words)
        return self.answer


RIG = None


def setup(machine):
    global RIG
    RIG = Rig(machine)


def run_case(machine, case):
    rig = RIG
    rig.answer = case["answer"]
    rig.seen = []
    eax = machine.call(FUNC, *case["stack"], ecx=case["ecx"], edx=case["edx"], limit=LIMIT, require_return=True)
    return eax, list(rig.seen)


def model(case, zero=0, swap=False):
    s = case["stack"]
    a, b = (s[3], s[4]) if not swap else (s[4], s[3])
    words = [case["ecx"], case["edx"], s[0], a, b, zero, s[1], s[2], s[5], s[6] & 0xFFFF]
    return case["answer"], [words]


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "zero_is_1":
        return model(case, zero=1)
    if name == "swap_45":
        return model(case, swap=True)
    if name == "shift_stack":
        c = dict(case)
        c["stack"] = case["stack"][1:] + case["stack"][:1]
        return model(c)
    if name == "answer_0":
        c = dict(case)
        c["answer"] = 0
        return model(c)
    if name == "duplicate_request":
        answer, requests = model(case)
        return answer, requests + requests
    raise ValueError(name)


MUTATIONS = {
    "zero_is_1": "request +0x14 set to 1 instead of 0",
    "swap_45": "stack words 4 and 5 swapped",
    "shift_stack": "stack words placed one slot off",
    "answer_0": "inner answer not returned",
    "duplicate_request": "inner request submitted twice",
}

FIXED_CASES = [
    {"ecx": 0x11, "edx": 0x22, "stack": [1, 2, 3, 4, 5, 6, 7], "answer": 0x55},
    {"ecx": 0, "edx": 0xFFFFFFFF, "stack": [0x10, 0x20, 0x30, 0x40, 0x50, 0x60, 0x1ABCD], "answer": 0},
    {"ecx": 5, "edx": 6, "stack": [7, 8, 9, 10, 11, 12, 0xFFFF], "answer": 1},
]


def make_case(rng):
    return {"ecx": rng.randrange(0, 0x100000000), "edx": rng.randrange(0, 0x100000000),
            "stack": [rng.randrange(0, 0x100000000) for _ in range(7)], "answer": rng.randrange(0, 0x1000)}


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
