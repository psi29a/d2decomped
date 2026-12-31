# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0059bb40 (town_npc_alert) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python town_npc_alert.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_0059bb40

FUN_0059bb40 (0x0059bb40..0x0059bbb0, 113 bytes) is a quest balloon over
the town NPCs. Fastcall with the quest record in ECX and the NPC class in
EDX, plus three stack words (ret 0xc); the quest bits are the second stack
word [ebp+0xc]. For NPC classes 0xb0, 0xaf, 0xc7, 0xb1, 0xca, 0xf4, 0xd2,
0xc9, 0xc8 and 0xb2 it answers FUN_0065c310(bits, 0xd, 1) when that is 1,
and 0 otherwise; any other class answers 0 without the call. The callee is
stubbed and recorded.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
LIMIT = 4000
SEED = 675
NAME = "town_npc_alert"

FUNC = 0x0059BB40
QUEST_BIT = 0x0065C310
TOWN = [0xB0, 0xAF, 0xC7, 0xB1, 0xCA, 0xF4, 0xD2, 0xC9, 0xC8, 0xB2]

RIG = None


class Rig:
    def __init__(self, machine):
        self.case = None
        self.bits = 0
        self.calls = []
        machine.hook(QUEST_BIT, self._bit, 3)

    def _bit(self, e):
        self.calls.append(("bit", e.arg(0) == self.bits, e.arg(1), e.arg(2)))
        return self.case["bit"]


def setup(machine):
    global RIG
    RIG = Rig(machine)


def run_case(machine, case):
    rig = RIG
    rig.case = case
    rig.calls = []
    rig.bits = machine.alloc(0x20)
    ret = machine.call(FUNC, 0x1111, rig.bits, 0x2222, edx=case["npc"], limit=LIMIT, require_return=True)
    return ret & 0xFF, rig.calls


def model(case, town=None, quest=0xD, bit=1):
    town = TOWN if town is None else town
    calls = []
    if case["npc"] not in town:
        return 0, calls
    calls.append(("bit", True, quest, bit))
    if case["bit"] == 1:
        return 1, calls
    return 0, calls


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "drop_b2":
        return model(case, town=[n for n in TOWN if n != 0xB2])
    if name == "quest_c":
        return model(case, quest=0xC)
    if name == "bit_0":
        return model(case, bit=0)
    if name == "bit_nonzero":
        out, calls = model(case)
        if calls and case["bit"] != 0:
            return 1, calls
        return out, calls
    raise ValueError(name)


MUTATIONS = {
    "drop_b2": "NPC class 0xb2 not accepted",
    "quest_c": "quest 0xc tested",
    "bit_0": "bit 0 tested",
    "bit_nonzero": "any nonzero bit accepted",
}

FIXED_CASES = (
    [{"npc": n, "bit": 1} for n in TOWN]
    + [{"npc": 0xB2, "bit": 0}, {"npc": 0xB0, "bit": 2}, {"npc": 0xB3, "bit": 1}, {"npc": 0, "bit": 1}]
)


def make_case(rng):
    return {"npc": rng.choice(TOWN + TOWN + [0xB3, 0xAE, 0xCB, 1]), "bit": rng.choice([0, 1, 1, 2, 0xFFFFFFFF])}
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
