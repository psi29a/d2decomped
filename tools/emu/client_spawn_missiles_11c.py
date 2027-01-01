# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0046b680 (client_spawn_missiles_11c) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python client_spawn_missiles_11c.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_0046b680

FUN_0046b680 (0x0046b680..0x0046b700, 129 bytes) takes the dying unit in
ECX and no stack word (plain RET). It zeroes a 0x5c-byte missile spawn
record, sets its missile 0x11c (+0x10), owner and source the unit (+4,
+8) and +0x30 = 1, and creates it with FUN_004cd540; when that answers a
missile, FUN_0064a710(missile, 0x32) tags it. It then zeroes the record
again and creates missiles 0x128 and 0x125 the same way, without tagging.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
LIMIT = 20000
SEED = 700
NAME = "client_spawn_missiles_11c"

FUNC = 0x0046B680
MISSILE_CREATE = 0x004CD540
MISSILE_TAG = 0x0064A710


class Rig:
    def __init__(self, machine):
        self.machine = machine
        self.case = None
        self.calls = []
        self.unit = machine.alloc(0x40)
        self.made = machine.alloc(0x40)
        machine.hook(MISSILE_CREATE, self._create, 0)
        machine.hook(MISSILE_TAG, self._tag, 2)

    def _create(self, engine):
        rec = engine.mu.reg_read(UC_X86_REG_ECX)
        data = self.machine.read(rec, 0x5C)
        words = [int.from_bytes(data[i:i + 4], "little") for i in range(0, 0x5C, 4)]
        index = len([c for c in self.calls if c[0] == "create"])
        self.calls.append(("create", self.machine.r32(rec + 0x10),
                           self.machine.r32(rec + 4) == self.unit,
                           self.machine.r32(rec + 8) == self.unit,
                           self.machine.r32(rec + 0x30),
                           sum(1 for i, w in enumerate(words) if w and i not in (1, 2, 4, 0xC))))
        if index == 0 and self.case["first_null"]:
            return 0
        return self.made + 0x10 * index

    def _tag(self, engine):
        target = engine.arg(0)
        self.calls.append(("tag", "null" if target == 0 else target - self.made, engine.arg(1)))
        return 0


RIG = None


def setup(machine):
    global RIG
    RIG = Rig(machine)


def run_case(machine, case):
    rig = RIG
    rig.case = case
    rig.calls = []
    machine.call(FUNC, ecx=rig.unit, limit=LIMIT, require_return=True)
    return rig.calls


def model(case, first=0x11C, tag=0x32):
    calls = [("create", first, True, True, 1, 0)]
    if not case["first_null"]:
        calls.append(("tag", 0, tag))
    calls.append(("create", 0x128, True, True, 1, 0))
    calls.append(("create", 0x125, True, True, 1, 0))
    return calls


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "first_is_0x11b":
        return model(case, first=0x11B)
    if name == "tag_is_0x31":
        return model(case, tag=0x31)
    if name == "tag_always":
        calls = model(case)
        if case["first_null"]:
            calls.insert(1, ("tag", "null", 0x32))
        return calls
    if name == "order_swapped":
        calls = model(case)
        calls[-1], calls[-2] = calls[-2], calls[-1]
        return calls
    raise ValueError(name)


MUTATIONS = {
    "first_is_0x11b": "first missile 0x11b",
    "tag_is_0x31": "first missile tagged 0x31",
    "tag_always": "tag call even when the first create answers null",
    "order_swapped": "0x125 created before 0x128",
}

FIXED_CASES = [{"first_null": False}, {"first_null": True}]


def make_case(rng):
    return {"first_null": rng.random() < 0.4}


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
