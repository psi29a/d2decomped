# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_005ca1b0 (skill_missile_do) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python skill_missile_do.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_005ca1b0

FUN_005ca1b0 (0x005ca1b0..0x005ca256, 166 bytes) starts a skill missile.
ECX is passed through, EDX is the target or null, and two stack words
(ret 8) are the skill id and a second argument. It answers 0 when the
skill id is negative or not below the skill count at txt +0xba0, where
txt is the pointer at 0x744304. The row is txt +0xb98 plus id times
0x23c. It answers 0 when the signed word at row +0x48 is negative or not
below the count at txt +0xb6c. A non-null target gets bit 0x40 set at
+0xc4. It calls FUN_00646ca0 with stack arguments target, row dword
+0x138, the skill id and the second argument. It then calls
FUN_0056ecb0 with ECX unchanged, EDX the signed word, and stack
arguments target, skill id, second argument and five zeros. When that
returns 0 it answers 0. Otherwise it calls FUN_0064a710 with that result
and the FUN_00646ca0 result, and answers 1. The callees are stubbed and
recorded with pointer labels.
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
SEED = 773
NAME = "skill_missile_do"

FUNC = 0x005CA1B0
PREP = 0x00646CA0
DO = 0x0056ECB0
FINISH = 0x0064A710
TXT_PTR = 0x00744304
ROWS = 4
STRIDE = 0x23C


class Rig:
    def __init__(self, machine):
        self.machine = machine
        self.txt = machine.alloc(0xC00)
        self.rows = machine.alloc(STRIDE * ROWS)
        self.target = machine.alloc(0x100)
        self.selfp = machine.alloc(0x10)
        self.calls = []
        machine.w32(TXT_PTR, self.txt)
        machine.hook(PREP, self._prep, 4)
        machine.hook(DO, self._do, 8)
        machine.hook(FINISH, self._finish, 2)

    def reset(self, case):
        self.case = case
        self.calls = []

    def label(self, ptr):
        if ptr == 0:
            return "null"
        if ptr == self.target:
            return "target"
        if ptr == self.selfp:
            return "self"
        return "other"

    def _prep(self, e):
        self.calls.append(("prep", self.label(e.arg(0)), e.arg(1), e.arg(2), e.arg(3)))
        return self.case["prep"]

    def _do(self, e):
        self.calls.append(("do", self.label(e.mu.reg_read(UC_X86_REG_ECX)),
                           e.mu.reg_read(UC_X86_REG_EDX),
                           self.label(e.arg(0)), e.arg(1), e.arg(2),
                           e.arg(3), e.arg(4), e.arg(5), e.arg(6), e.arg(7)))
        return self.case["done"]

    def _finish(self, e):
        self.calls.append(("finish", e.arg(0), e.arg(1)))
        return 0


RIG = None


def setup(machine):
    global RIG
    RIG = Rig(machine)


def run_case(machine, case):
    rig = RIG
    rig.reset(case)
    snap = dict(case)
    machine.w32(rig.txt + 0xBA0, snap["skill_count"])
    machine.w32(rig.txt + 0xB6C, snap["span_count"])
    machine.w32(rig.txt + 0xB98, rig.rows)
    for i, word in enumerate(snap["words"]):
        machine.mu.mem_write(rig.rows + i * STRIDE + 0x48, (word & 0xFFFF).to_bytes(2, "little"))
        machine.w32(rig.rows + i * STRIDE + 0x138, snap["missile"])
    machine.w32(rig.target + 0xC4, snap["flags"])
    target = rig.target if snap["has_target"] else 0
    answer = machine.call(FUNC, snap["skill"] & 0xFFFFFFFF, snap["arg2"],
                          ecx=rig.selfp, edx=target, limit=LIMIT, require_return=True)
    flags = machine.r32(rig.target + 0xC4)
    return answer & 0xFFFFFFFF, flags, list(rig.calls)


def signed16(v):
    v &= 0xFFFF
    return v - 0x10000 if v >= 0x8000 else v


def signed32(v):
    v &= 0xFFFFFFFF
    return v - (1 << 32) if v >= 1 << 31 else v


def model(case, allow_zero_word=True, edx_is_word=True):
    calls = []
    flags = case["flags"]
    skill = signed32(case["skill"])
    if skill < 0 or skill >= case["skill_count"]:
        return 0, flags, calls
    word = signed16(case["words"][skill])
    if word < 0 or (not allow_zero_word and word == 0) or word >= case["span_count"]:
        return 0, flags, calls
    if case["has_target"]:
        flags |= 0x40
    calls.append(("prep", "target" if case["has_target"] else "null",
                  case["missile"], case["skill"] & 0xFFFFFFFF, case["arg2"]))
    edx = word & 0xFFFFFFFF if edx_is_word else (case["skill"] + word) & 0xFFFFFFFF
    calls.append(("do", "self", edx, "target" if case["has_target"] else "null",
                  case["skill"] & 0xFFFFFFFF, case["arg2"], 0, 0, 0, 0, 0))
    if case["done"] == 0:
        return 0, flags, calls
    calls.append(("finish", case["done"], case["prep"]))
    return 1, flags, calls


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "zero_word_rejected":
        return model(case, allow_zero_word=False)
    if name == "edx_skill_plus_word":
        return model(case, edx_is_word=False)
    if name == "done_ignored":
        out = model(dict(case, done=1))
        return out
    if name == "flag_not_set":
        ans, flags, calls = model(case)
        return ans, case["flags"], calls
    raise ValueError(name)


MUTATIONS = {
    "zero_word_rejected": "signed word +0x48 of 0 rejected",
    "edx_skill_plus_word": "FUN_0056ecb0 EDX is skill plus the word",
    "done_ignored": "FUN_0056ecb0 result treated as nonzero",
    "flag_not_set": "target bit 0x40 not set",
}

BASE = {"skill": 1, "arg2": 0x55, "has_target": 1, "flags": 0, "skill_count": 4,
        "span_count": 10, "words": [0, 4, 0xFFFF, 3], "missile": 0x77, "prep": 0x88, "done": 1}

FIXED_CASES = [
    dict(BASE),
    dict(BASE, skill=0),
    dict(BASE, has_target=0),
    dict(BASE, done=0),
    dict(BASE, skill=2),
    dict(BASE, skill=0xFFFFFFFF),
    dict(BASE, skill=4),
    dict(BASE, span_count=4),
    dict(BASE, flags=1),
]


def make_case(rng):
    return {"skill": rng.choice([0, 1, 2, 3, 4, 0xFFFFFFFF]), "arg2": rng.randrange(1 << 8),
            "has_target": rng.choice([0, 1]), "flags": rng.choice([0, 1]),
            "skill_count": 4, "span_count": rng.choice([3, 4, 10]),
            "words": [rng.choice([0, 1, 3, 4, 0xFFFF]) for _ in range(ROWS)],
            "missile": rng.randrange(1, 50), "prep": rng.randrange(1, 50),
            "done": rng.choice([0, 1, 2])}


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
