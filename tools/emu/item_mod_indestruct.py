# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0065d270 (item_mod_indestruct) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python item_mod_indestruct.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_0065d270

FUN_0065d270 (0x0065d270..0x0065d2a2, 53 bytes) is the indestructible item
mod, stdcall with seven stack arguments (ret 0x1c), and returns 1. The target
is the seventh argument (at +0x20) when it is non-null and a unit of type 4
(item); otherwise it is the first argument (at +8). It sets stat 0x49 (max
durability) and then stat 0x48 (durability) to 0 on the target through
FUN_00627260(target, stat, 0, 0).
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
LIMIT = 2000

FUNC = 0x0065D270
SET_STAT = 0x00627260


class Rig:
    def __init__(self, machine, ids):
        self.reset(ids)
        machine.hook(SET_STAT, self._on_set, 4)

    def reset(self, ids):
        self.calls = []
        self.ids = ids

    def _on_set(self, e):
        self.calls.append((self.ids.get(e.arg(0), "other"), e.arg(1), e.arg(2), e.arg(3)))
        return 0


def run_case(machine, case):
    first = machine.alloc(0x20)
    last = machine.alloc(0x20)
    machine.w32(first, case["first_type"])
    machine.w32(last, case["last_type"])
    ids = {first: "first", last: "last"}
    last_arg = 0 if case["last_null"] else last
    rig = getattr(machine, "_oracle_rig", None)
    if rig is None:
        rig = Rig(machine, ids)
        machine._oracle_rig = rig
    else:
        rig.reset(ids)
    eax = machine.call(FUNC, first, 0, 0, 0, 0, 0, last_arg, limit=LIMIT, require_return=True)
    return eax, rig.calls


def model(case, type_test=4, order=(0x49, 0x48), ret=1, value=0):
    use_last = (not case["last_null"]) and case["last_type"] == type_test
    target = "last" if use_last else "first"
    return ret, [(target, s, value, value) for s in order]


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "type_3":
        return model(case, type_test=3)
    if name == "swapped_stats":
        return model(case, order=(0x48, 0x49))
    if name == "returns_zero":
        return model(case, ret=0)
    if name == "value_one":
        return model(case, value=1)
    if name == "always_first":
        c = dict(case)
        c["last_null"] = True
        return model(c)
    raise ValueError(name)


MUTATIONS = {
    "type_3": "seventh argument accepted when its type is 3",
    "swapped_stats": "stat 0x48 set before 0x49",
    "returns_zero": "returns 0 instead of 1",
    "value_one": "stats set to 1 instead of 0",
    "always_first": "always uses the first argument",
}

FIXED_CASES = [
    {"first_type": 4, "last_type": 4, "last_null": False},
    {"first_type": 4, "last_type": 1, "last_null": False},
    {"first_type": 4, "last_type": 4, "last_null": True},
    {"first_type": 4, "last_type": 0, "last_null": False},
    {"first_type": 1, "last_type": 3, "last_null": False},
]


def make_case(rng):
    return {"first_type": rng.choice([4, 4, 1]), "last_type": rng.choice([4, 4, 1, 3, 0]),
            "last_null": rng.random() < 0.25}

def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", default=os.environ.get("D2_GAME_EXE", ""))
    ap.add_argument("--count", type=int, default=30)
    ap.add_argument("--seed", type=int, default=544)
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
    print(f"PASS: item_mod_indestruct ({len(cases)} cases, {len(MUTATIONS)} mutants)")


if __name__ == "__main__":
    main()
