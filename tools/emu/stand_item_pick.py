# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00555e00 (stand_item_pick) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python stand_item_pick.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_00555e00

FUN_00555e00 (0x00555e00..0x00555e6f, 112 bytes) decides whether an
armor.txt / weapons.txt row suits an armor stand or weapon rack. The item
level is in EAX (at most 0 becomes 1), the row in ESI, the wanted class in
EDI (-1 any), and two stack words (ret 8): a seed and a flag. It answers 0
when byte +0x133 of the row is 0, when byte +0x12a is nonzero, or when
byte +0xfd is above the item level. When the flag is 0 it computes
byte +0xfc minus FUN_006427f0(item level) and, when that is positive,
answers 0 if FUN_0045c3e0(seed, that difference) is nonzero. Finally, when
EDI is not -1, the row's signed word +0x11e must equal EDI. Otherwise it
answers 1. The callees are stubbed and recorded.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
LIMIT = 4000
SEED = 667
NAME = "stand_item_pick"

FUNC = 0x00555E00
ACT_OF = 0x006427F0
RAND_BELOW = 0x0045C3E0

RIG = None


class Rig:
    def __init__(self, machine):
        self.case = None
        self.seed = 0
        self.calls = []
        machine.hook(ACT_OF, self._act, 1)
        machine.hook(RAND_BELOW, self._rand, 0)

    def _act(self, e):
        self.calls.append(("act", e.arg(0)))
        return self.case["act"]

    def _rand(self, e):
        self.calls.append(("rand", e.mu.reg_read(emu.UC_X86_REG_ECX) == self.seed,
                           e.mu.reg_read(emu.UC_X86_REG_EDX)))
        return self.case["roll"]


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
    row = machine.alloc(0x200)
    seed = machine.alloc(0x10)
    rig.seed = seed
    machine.mu.mem_write(row + 0x133, bytes([case["b133"]]))
    machine.mu.mem_write(row + 0x12A, bytes([case["b12a"]]))
    machine.mu.mem_write(row + 0xFD, bytes([case["level"]]))
    machine.mu.mem_write(row + 0xFC, bytes([case["rarity"]]))
    w = case["cls"] & 0xFFFF
    machine.mu.mem_write(row + 0x11E, bytes([w & 0xFF, w >> 8]))
    ret = machine.call(FUNC, seed, case["flag"], ecx=0, edx=0, limit=LIMIT, require_return=True,
                       regs={"eax": case["ilvl"] & 0xFFFFFFFF, "esi": row, "edi": case["want"] & 0xFFFFFFFF})
    return ret & 0xFFFFFFFF, rig.calls


def model(case, min_level=1):
    calls = []
    ilvl = s32(case["ilvl"])
    if ilvl <= 0:
        ilvl = min_level
    if case["b133"] == 0 or case["b12a"] != 0 or case["level"] > ilvl:
        return 0, calls
    if case["flag"] == 0:
        calls.append(("act", ilvl & 0xFFFFFFFF))
        diff = case["rarity"] - (case["act"] & 0xFF)
        if diff > 0:
            calls.append(("rand", True, diff))
            if case["roll"] != 0:
                return 0, calls
    if s32(case["want"]) != -1 and s32(case["cls"] if case["cls"] < 0x8000 else case["cls"] - 0x10000) != s32(case["want"]):
        return 0, calls
    return 1, calls


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "min_level_0":
        return model(case, min_level=0)
    if name == "flag_inverted":
        altered = dict(case)
        altered["flag"] = 0 if case["flag"] != 0 else 1
        return model(altered)
    if name == "class_ignored":
        altered = dict(case)
        altered["want"] = 0xFFFFFFFF
        return model(altered)
    if name == "roll_zero_fails":
        altered = dict(case)
        altered["roll"] = 0 if case["roll"] != 0 else 1
        return model(altered)
    raise ValueError(name)


MUTATIONS = {
    "min_level_0": "item level 0 kept as 0",
    "flag_inverted": "flag sense reversed",
    "class_ignored": "wanted class not compared",
    "roll_zero_fails": "random roll accepted when nonzero",
}

FIXED_CASES = [
    {"ilvl": 5, "b133": 1, "b12a": 0, "level": 3, "rarity": 5, "act": 1, "flag": 0, "roll": 0, "cls": 2, "want": 2},
    {"ilvl": 0, "b133": 1, "b12a": 0, "level": 1, "rarity": 0, "act": 0, "flag": 1, "roll": 0, "cls": 2, "want": -1},
    {"ilvl": -3, "b133": 1, "b12a": 0, "level": 1, "rarity": 0, "act": 0, "flag": 1, "roll": 0, "cls": 2, "want": -1},
    {"ilvl": 5, "b133": 0, "b12a": 0, "level": 3, "rarity": 5, "act": 1, "flag": 0, "roll": 0, "cls": 2, "want": 2},
    {"ilvl": 5, "b133": 1, "b12a": 1, "level": 3, "rarity": 5, "act": 1, "flag": 0, "roll": 0, "cls": 2, "want": 2},
    {"ilvl": 2, "b133": 1, "b12a": 0, "level": 3, "rarity": 5, "act": 1, "flag": 0, "roll": 0, "cls": 2, "want": 2},
    {"ilvl": 5, "b133": 1, "b12a": 0, "level": 3, "rarity": 5, "act": 1, "flag": 0, "roll": 1, "cls": 2, "want": 2},
    {"ilvl": 5, "b133": 1, "b12a": 0, "level": 3, "rarity": 1, "act": 1, "flag": 0, "roll": 1, "cls": 2, "want": 2},
    {"ilvl": 5, "b133": 1, "b12a": 0, "level": 3, "rarity": 5, "act": 1, "flag": 1, "roll": 1, "cls": 2, "want": 2},
    {"ilvl": 5, "b133": 1, "b12a": 0, "level": 3, "rarity": 5, "act": 1, "flag": 1, "roll": 1, "cls": 2, "want": 3},
    {"ilvl": 5, "b133": 1, "b12a": 0, "level": 3, "rarity": 5, "act": 1, "flag": 1, "roll": 1, "cls": 0xFFFF, "want": -1},
    {"ilvl": 5, "b133": 1, "b12a": 0, "level": 3, "rarity": 5, "act": 1, "flag": 1, "roll": 1, "cls": 0xFFFF, "want": 0xFFFF},
]


def make_case(rng):
    return {"ilvl": rng.choice([-3, 0, 1, 2, 5, 9]), "b133": rng.choice([0, 1, 1, 2]),
            "b12a": rng.choice([0, 0, 1]), "level": rng.randrange(0, 6), "rarity": rng.randrange(0, 6),
            "act": rng.randrange(0, 4), "flag": rng.choice([0, 0, 1]), "roll": rng.choice([0, 0, 1, 3]),
            "cls": rng.choice([0, 1, 2, 3, 0xFFFF, 0x8000]), "want": rng.choice([-1, 0, 1, 2, 3, -1])}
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
