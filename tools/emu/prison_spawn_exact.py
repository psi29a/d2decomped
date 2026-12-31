# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_005b3130 (prison_spawn_exact) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python prison_spawn_exact.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_005b3130

FUN_005b3130 (0x005b3130..0x005b31a0, 113 bytes) makes a bone prison
monster on its spot. Fastcall with the game in ECX and a second register
argument in EDX, plus seven stack words (ret 0x1c). It builds a 0x28-byte
spawn record on the stack: +0 game, +4 EDX, +8 0, +0xc arg2, +0x10 arg3,
+0x14 0, +0x18 arg0, +0x1c arg1, +0x20 arg4 and the word +0x24 = arg6,
then calls FUN_005b2a00(record). When that returns a unit, it calls
FUN_0058f030(game, unit, [unit+0xc], 1, 1, arg5) and answers the unit;
otherwise it answers 0. The callees are stubbed and recorded.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
LIMIT = 4000
SEED = 676
NAME = "prison_spawn_exact"

FUNC = 0x005B3130
SPAWN = 0x005B2A00
ATTACH = 0x0058F030

RIG = None


class Rig:
    def __init__(self, machine):
        self.case = None
        self.game = 0
        self.unit = 0
        self.calls = []
        machine.hook(SPAWN, self._spawn, 0)
        machine.hook(ATTACH, self._attach, 4)

    def _spawn(self, e):
        rec = e.mu.reg_read(emu.UC_X86_REG_ECX)
        fields = tuple(e.r32(rec + off) for off in (0, 4, 8, 0xC, 0x10, 0x14, 0x18, 0x1C, 0x20))
        word = e.r16(rec + 0x24)
        fields = tuple(self.game if i == 0 and v == self.game else v for i, v in enumerate(fields))
        self.calls.append(("spawn", fields[0] == self.game, fields[1:], word))
        return self.unit if self.case["spawn"] else 0

    def _attach(self, e):
        self.calls.append(("attach", e.mu.reg_read(emu.UC_X86_REG_ECX) == self.game,
                           e.mu.reg_read(emu.UC_X86_REG_EDX) == self.unit,
                           e.arg(0), e.arg(1), e.arg(2), e.arg(3)))
        return 0


def setup(machine):
    global RIG
    RIG = Rig(machine)


def run_case(machine, case):
    rig = RIG
    rig.case = case
    rig.calls = []
    rig.game = machine.alloc(0x40)
    rig.unit = machine.alloc(0x20)
    machine.w32(rig.unit + 0xC, case["uid"])
    a = case["args"]
    ret = machine.call(FUNC, a[0], a[1], a[2], a[3], a[4], a[5], a[6],
                       ecx=rig.game, edx=case["edx"], limit=LIMIT, require_return=True)
    return (ret == rig.unit if case["spawn"] else ret == 0), rig.calls


def model(case, flag=1):
    a = case["args"]
    calls = [("spawn", True, (case["edx"], 0, a[2], a[3], 0, a[0], a[1], a[4]), a[6] & 0xFFFF)]
    if not case["spawn"]:
        return True, calls
    calls.append(("attach", True, True, case["uid"], flag, 1, a[5]))
    return True, calls


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "attach_flag_0":
        return model(case, flag=0)
    if name == "args_swapped":
        a = case["args"]
        calls = [("spawn", True, (case["edx"], 0, a[0], a[1], 0, a[2], a[3], a[4]), a[6] & 0xFFFF)]
        if case["spawn"]:
            calls.append(("attach", True, True, case["uid"], 1, 1, a[5]))
        return True, calls
    if name == "word_from_arg5":
        out, calls = model(case)
        a = case["args"]
        calls = [c if c[0] != "spawn" else (c[0], c[1], c[2], a[5] & 0xFFFF) for c in calls]
        return out, calls
    if name == "attach_even_if_null":
        out, calls = model(case)
        if not case["spawn"]:
            calls = calls + [("attach", True, True, case["uid"], 1, 1, case["args"][5])]
        return out, calls
    raise ValueError(name)


MUTATIONS = {
    "attach_flag_0": "attach called with 0 instead of 1",
    "args_swapped": "stack args 0 and 1 stored swapped",
    "word_from_arg5": "record word +0x24 taken from arg5",
    "attach_even_if_null": "attach called when no unit was made",
}

FIXED_CASES = [
    {"edx": 0x10, "args": [1, 2, 3, 4, 5, 6, 0x1234], "spawn": 1, "uid": 0x55},
    {"edx": 0x10, "args": [1, 2, 3, 4, 5, 6, 0x1234], "spawn": 0, "uid": 0x55},
    {"edx": 0xFFFFFFFF, "args": [9, 8, 7, 6, 5, 4, 0x1ABCD], "spawn": 1, "uid": 1},
    {"edx": 0, "args": [0, 0, 0, 0, 0, 0, 0], "spawn": 1, "uid": 0},
    {"edx": 3, "args": [1, 1, 2, 2, 3, 3, 7], "spawn": 0, "uid": 8},
]


def make_case(rng):
    return {"edx": rng.randrange(1 << 32), "args": [rng.randrange(1 << 32) for _ in range(7)],
            "spawn": rng.choice([0, 1, 1]), "uid": rng.randrange(1 << 32)}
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
