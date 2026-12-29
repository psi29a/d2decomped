# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_005d2420 (minion_spawn_start) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python minion_spawn_start.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_005d2420

FUN_005d2420 (0x005d2420..0x005d248f, 112 bytes) is AI start 62, the
minion spawner. EDX is the caster, plus two stack words (ret 8). It takes
the caster's selected skill FUN_00620250(caster) and answers 0 when there
is none. Otherwise FUN_0056e620(caster, 1, arg0, arg1, &a, &b, &c) gives
three outputs; FUN_00644560(skill, its result), FUN_006445a0(skill, b),
FUN_006445e0(skill, c) and FUN_00644620(skill, a) store them, and the
function answers 1. The callees are stubbed and recorded.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_EBP

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
LIMIT = 4000
SEED = 671
NAME = "minion_spawn_start"

FUNC = 0x005D2420
SKILL_LIST = 0x00620250
SPAWN_POS = 0x0056E620
SET_18 = 0x00644560
SET_B = 0x006445A0
SET_C = 0x006445E0
SET_A = 0x00644620

RIG = None


class Rig:
    def __init__(self, machine):
        self.case = None
        self.unit = 0
        self.skill = 0
        self.calls = []
        machine.hook(SKILL_LIST, self._skill, 1)
        machine.hook(SPAWN_POS, self._pos, 5)
        machine.hook(SET_18, self._set("s18"), 2)
        machine.hook(SET_B, self._set("sb"), 2)
        machine.hook(SET_C, self._set("sc"), 2)
        machine.hook(SET_A, self._set("sa"), 2)

    def _skill(self, e):
        self.calls.append(("skill", e.arg(0) == self.unit))
        return self.skill if self.case["skill"] else 0

    def _pos(self, e):
        ebp = e.mu.reg_read(UC_X86_REG_EBP)
        slots = []
        for index, offset, name in ((2, 0xC, "local a"), (3, 4, "local b"), (4, 8, "local c")):
            value = e.arg(index)
            slots.append(name if value == ebp - offset else value)
        self.calls.append(("pos", e.mu.reg_read(emu.UC_X86_REG_ECX) == self.unit,
                           e.mu.reg_read(emu.UC_X86_REG_EDX), e.arg(0), e.arg(1), tuple(slots)))
        e.w32(e.arg(2), self.case["a"])
        e.w32(e.arg(3), self.case["b"])
        e.w32(e.arg(4), self.case["c"])
        return self.case["res"]

    def _set(self, tag):
        def hook(e):
            self.calls.append((tag, e.arg(0) == self.skill, e.arg(1)))
            return 0
        return hook


def setup(machine):
    global RIG
    RIG = Rig(machine)


def run_case(machine, case):
    rig = RIG
    rig.case = case
    rig.calls = []
    rig.unit = machine.alloc(0x100)
    rig.skill = machine.alloc(0x40)
    ret = machine.call(FUNC, case["arg0"], case["arg1"], edx=rig.unit, limit=LIMIT, require_return=True)
    return ret & 0xFFFFFFFF, rig.calls


def model(case, mode=1):
    calls = [("skill", True)]
    if not case["skill"]:
        return 0, calls
    calls.append(("pos", True, mode, case["arg0"], case["arg1"], ("local a", "local b", "local c")))
    calls.append(("s18", True, case["res"]))
    calls.append(("sb", True, case["b"]))
    calls.append(("sc", True, case["c"]))
    calls.append(("sa", True, case["a"]))
    return 1, calls


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "mode_0":
        return model(case, mode=0)
    if name == "outputs_swapped":
        out, calls = model(case)
        calls = [(c[0], c[1], case["c"] if c[0] == "sb" else case["b"] if c[0] == "sc" else (c[2] if len(c) > 2 else None)) for c in calls]
        return out, calls
    if name == "null_skill_ok":
        if not case["skill"]:
            return 1, [("skill", True)]
        return model(case)
    if name == "result_ignored":
        out, calls = model(case)
        calls = [(c[0], c[1], 0 if c[0] == "s18" else (c[2] if len(c) > 2 else None)) for c in calls]
        return out, calls
    raise ValueError(name)


MUTATIONS = {
    "mode_0": "FUN_0056e620 called with EDX 0",
    "outputs_swapped": "outputs b and c stored swapped",
    "null_skill_ok": "missing skill still answers 1",
    "result_ignored": "FUN_0056e620 result not stored",
}

FIXED_CASES = [
    {"skill": 1, "arg0": 11, "arg1": 22, "a": 1, "b": 2, "c": 3, "res": 4},
    {"skill": 0, "arg0": 11, "arg1": 22, "a": 1, "b": 2, "c": 3, "res": 4},
    {"skill": 1, "arg0": 0, "arg1": 0xFFFFFFFF, "a": 9, "b": 8, "c": 7, "res": 0},
    {"skill": 1, "arg0": 5, "arg1": 6, "a": 0, "b": 0, "c": 1, "res": 0xFFFFFFFF},
]


def make_case(rng):
    return {"skill": rng.choice([1, 1, 1, 0]), "arg0": rng.randrange(1 << 32), "arg1": rng.randrange(1 << 32),
            "a": rng.randrange(1 << 32), "b": rng.randrange(1 << 32), "c": rng.randrange(1 << 32),
            "res": rng.randrange(1 << 32)}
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
