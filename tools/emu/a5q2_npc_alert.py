# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00588340 (a5q2_npc_alert) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python a5q2_npc_alert.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_00588340

FUN_00588340 (0x00588340..0x005883d8, 153 bytes) is the act 5 quest 2 NPC
alert check, fastcall ECX quest record, EDX NPC class, three stack words
(ret 0xc) of which the second, the quest bits, is read. For class 0x203
and record state +0xc == 1, it answers 1 when bits 0 and 1 of the record's
quest (+0xe0) are both clear, else 0. For class 0x203 and another state,
it answers 1 when bit 1 of the record's quest is set, else 0. For class
0x216 it answers 1 when bits 0 and 1 of quest 0x24 are both clear, else 0.
Any other class answers 0. Bits are read with FUN_0065c310, stubbed from
the case and recorded with the bits pointer labelled.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
LIMIT = 4000
SEED = 748
NAME = "a5q2_npc_alert"

FUNC = 0x00588340
QUEST_BIT = 0x0065C310


class Rig:
    def __init__(self, machine):
        self.machine = machine
        self.record = machine.alloc(0x100)
        self.bits = machine.alloc(0x40)
        self.calls = []
        machine.hook(QUEST_BIT, self._bit, 3)

    def reset(self, case):
        self.case = case
        self.calls = []

    def label(self, ptr):
        if ptr == 0:
            return "null"
        return "bits" if ptr == self.bits else "other"

    def _bit(self, e):
        self.calls.append((self.label(e.arg(0)), e.arg(1), e.arg(2)))
        return self.case["bits"].get(f"{e.arg(1)}:{e.arg(2)}", 0)


RIG = None


def setup(machine):
    global RIG
    RIG = Rig(machine)


def run_case(machine, case):
    rig = RIG
    rig.reset(case)
    snap = dict(case)
    machine.mu.mem_write(rig.record + 0xC, bytes([snap["state"]]))
    machine.w32(rig.record + 0xE0, snap["quest"])
    answer = machine.call(FUNC, snap["arg0"], rig.bits, snap["arg2"], ecx=rig.record, edx=snap["npc"],
                          limit=LIMIT, require_return=True)
    return answer & 0xFF, list(rig.calls)


def model(case, npc_a=0x203, npc_b=0x216, quest_b=0x24):
    calls = []
    q = case["quest"]

    def ask(quest, index):
        calls.append(("bits", quest, index))
        return case["bits"].get(f"{quest}:{index}", 0) != 0

    if case["npc"] == npc_a:
        if case["state"] == 1:
            if ask(q, 0):
                return 0, calls
            return (0 if ask(q, 1) else 1), calls
        return (1 if ask(q, 1) else 0), calls
    if case["npc"] == npc_b:
        if ask(quest_b, 0):
            return 0, calls
        return (0 if ask(quest_b, 1) else 1), calls
    return 0, calls


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "npc_a_0x204":
        return model(case, npc_a=0x204)
    if name == "npc_b_0x217":
        return model(case, npc_b=0x217)
    if name == "quest_b_0x25":
        return model(case, quest_b=0x25)
    if name == "state_ignored":
        return model(dict(case, state=1))
    raise ValueError(name)


MUTATIONS = {
    "npc_a_0x204": "class 0x204 taken as class 0x203",
    "npc_b_0x217": "class 0x217 taken as class 0x216",
    "quest_b_0x25": "quest 0x25 bits read instead of quest 0x24",
    "state_ignored": "record state +0xc ignored for class 0x203",
}

BASE = {"npc": 0x203, "state": 1, "quest": 0x23, "bits": {}, "arg0": 0x1111, "arg2": 0x2222}

FIXED_CASES = [
    dict(BASE),
    dict(BASE, bits={"35:0": 1}),
    dict(BASE, bits={"35:1": 1}),
    dict(BASE, state=2),
    dict(BASE, state=2, bits={"35:1": 1}),
    dict(BASE, npc=0x216),
    dict(BASE, npc=0x216, bits={"36:0": 1}),
    dict(BASE, npc=0x216, bits={"36:1": 1}),
    dict(BASE, npc=0x204),
    dict(BASE, npc=0x217),
]


def make_case(rng):
    keys = ["35:0", "35:1", "36:0", "36:1", "37:0", "37:1"]
    return {"npc": rng.choice([0x203, 0x203, 0x216, 0x216, 0x204]), "state": rng.choice([0, 1, 1, 2]),
            "quest": rng.choice([0x23, 0x23, 0x25]), "bits": {k: rng.choice([0, 0, 1]) for k in keys},
            "arg0": rng.randrange(1 << 32), "arg2": rng.randrange(1 << 32)}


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
