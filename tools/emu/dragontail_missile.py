# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_004f2720 (dragontail_missile) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python dragontail_missile.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_004f2720

FUN_004f2720 (0x004f2720..0x004f278c, 109 bytes) is the client's skill do 7
that sends the dragontail missile. Fastcall with the unit in ECX and the
Skills row index in EDX, plus one stack word (ret 4). It answers 0 when
FUN_004648f0(unit) is 0, when the index is negative or not below the
Skills count [[0x744304]+0xba0], when the row pointer
[[0x744304]+0xb98] + index * 0x23c is null, or when
FUN_004f21b0(unit, index) is negative. Otherwise it calls
FUN_004c5470(unit, missile, index, stack word), sets bit 0x40 of the
unit's dword +0xc4 when the unit is not null, and answers 1. The three
callees are stubbed and recorded.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
LIMIT = 4000
SEED = 658
NAME = "dragontail_missile"

FUNC = 0x004F2720
TARGET_CHECKED = 0x004648F0
MISSILE_PICK = 0x004F21B0
CAST = 0x004C5470
TABLES = 0x00744304
STRIDE = 0x23C
FLAG = 0x40

RIG = None


class Rig:
    def __init__(self, machine):
        self.m = machine
        self.case = None
        self.unit = 0
        self.calls = []
        machine.hook(TARGET_CHECKED, self._target, 0)
        machine.hook(MISSILE_PICK, self._pick, 0)
        machine.hook(CAST, self._cast, 2)

    def _target(self, e):
        self.calls.append(("target", e.mu.reg_read(emu.UC_X86_REG_ECX) == self.unit))
        return self.case["target"]

    def _pick(self, e):
        self.calls.append(("pick", e.mu.reg_read(emu.UC_X86_REG_ECX) == self.unit,
                           e.mu.reg_read(emu.UC_X86_REG_EDX)))
        return self.case["missile"] & 0xFFFFFFFF

    def _cast(self, e):
        self.calls.append(("cast", e.mu.reg_read(emu.UC_X86_REG_ECX) == self.unit,
                           e.mu.reg_read(emu.UC_X86_REG_EDX), e.arg(0), e.arg(1)))
        return 0


def setup(machine):
    global RIG
    RIG = Rig(machine)


def s32(v):
    v &= 0xFFFFFFFF
    return v - (1 << 32) if v & 0x80000000 else v


def run_case(machine, case):
    rig = RIG
    rig.case = case
    rig.calls = []
    unit = machine.alloc(0x100) if case["unit"] else 0
    rig.unit = unit
    machine.w32(unit + 0xC4, case["flags"]) if unit else None
    tables = machine.alloc(0xC00)
    rows = machine.alloc(STRIDE * 4)
    machine.w32(TABLES, tables)
    machine.w32(tables + 0xBA0, case["count"])
    machine.w32(tables + 0xB98, case["base"] if case["null_rows"] else rows)
    ret = machine.call(FUNC, case["arg"], ecx=unit, edx=case["skill"] & 0xFFFFFFFF,
                       limit=LIMIT, require_return=True)
    flags = machine.r32(unit + 0xC4) if unit else None
    return ret & 0xFFFFFFFF, flags, rig.calls


def model(case, flag=FLAG, stride=STRIDE):
    calls = [("target", True)]
    skill = s32(case["skill"])
    if case["target"] == 0:
        return 0, case["flags"] if case["unit"] else None, calls
    if skill < 0 or skill >= s32(case["count"]):
        return 0, case["flags"] if case["unit"] else None, calls
    if case["null_rows"] and (case["base"] + skill * stride) & 0xFFFFFFFF == 0:
        return 0, case["flags"] if case["unit"] else None, calls
    calls.append(("pick", True, case["skill"] & 0xFFFFFFFF))
    if case["missile"] < 0:
        return 0, case["flags"] if case["unit"] else None, calls
    calls.append(("cast", True, case["missile"] & 0xFFFFFFFF, case["skill"] & 0xFFFFFFFF, case["arg"]))
    flags = case["flags"]
    if case["unit"]:
        flags = (flags | flag) & 0xFFFFFFFF
    return 1, flags if case["unit"] else None, calls


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "flag_0x20":
        return model(case, flag=0x20)
    if name == "missile_zero_fails":
        altered = dict(case)
        if altered["missile"] == 0:
            altered["missile"] = -1
        return model(altered)
    if name == "count_ignored":
        altered = dict(case)
        altered["count"] = 0x7FFFFFFF
        return model(altered)
    if name == "stride_0x238":
        return model(case, stride=0x238)
    raise ValueError(name)


MUTATIONS = {
    "flag_0x20": "bit 0x20 set instead of 0x40",
    "missile_zero_fails": "missile 0 treated as failure",
    "count_ignored": "Skills count not checked",
    "stride_0x238": "null-row test uses stride 0x238",
}

FIXED_CASES = [
    {"unit": 1, "target": 1, "skill": 1, "count": 4, "null_rows": 0, "base": 0, "missile": 5, "arg": 9, "flags": 0},
    {"unit": 1, "target": 0, "skill": 1, "count": 4, "null_rows": 0, "base": 0, "missile": 5, "arg": 9, "flags": 1},
    {"unit": 1, "target": 1, "skill": -1, "count": 4, "null_rows": 0, "base": 0, "missile": 5, "arg": 9, "flags": 1},
    {"unit": 1, "target": 1, "skill": 4, "count": 4, "null_rows": 0, "base": 0, "missile": 5, "arg": 9, "flags": 1},
    {"unit": 1, "target": 1, "skill": 3, "count": 4, "null_rows": 0, "base": 0, "missile": 5, "arg": 9, "flags": 1},
    {"unit": 1, "target": 1, "skill": 0, "count": 4, "null_rows": 1, "base": 0, "missile": 5, "arg": 9, "flags": 1},
    {"unit": 1, "target": 1, "skill": 1, "count": 4, "null_rows": 1, "base": 0, "missile": 5, "arg": 9, "flags": 1},
    {"unit": 1, "target": 1, "skill": 1, "count": 4, "null_rows": 0, "base": 0, "missile": -1, "arg": 9, "flags": 1},
    {"unit": 1, "target": 1, "skill": 1, "count": 4, "null_rows": 0, "base": 0, "missile": 0, "arg": 9, "flags": 0x10},
    {"unit": 0, "target": 1, "skill": 1, "count": 4, "null_rows": 0, "base": 0, "missile": 5, "arg": 9, "flags": 0},
    {"unit": 1, "target": 1, "skill": 2, "count": 4, "null_rows": 1, "base": 0, "missile": 5, "arg": 3, "flags": 0},
    {"unit": 1, "target": 1, "skill": 1, "count": 4, "null_rows": 1, "base": (-STRIDE) & 0xFFFFFFFF, "missile": 5, "arg": 3, "flags": 0},
    {"unit": 1, "target": 1, "skill": 2, "count": 4, "null_rows": 1, "base": (-2 * STRIDE) & 0xFFFFFFFF, "missile": 5, "arg": 3, "flags": 0},
]


def make_case(rng):
    return {"unit": rng.choice([1, 1, 1, 0]), "target": rng.choice([1, 1, 1, 0]),
            "skill": rng.choice([-1, 0, 1, 2, 3, 4, 5]), "count": rng.choice([3, 4, 5]),
            "null_rows": rng.choice([0, 0, 0, 1]), "base": rng.choice([0, (-STRIDE) & 0xFFFFFFFF, (-2 * STRIDE) & 0xFFFFFFFF]), "missile": rng.choice([-2, -1, 0, 5, 0x1234]),
            "arg": rng.randrange(1 << 32), "flags": rng.randrange(1 << 32)}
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
