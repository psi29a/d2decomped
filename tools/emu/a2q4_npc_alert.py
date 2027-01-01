# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0059aca0 (a2q4_npc_alert) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python a2q4_npc_alert.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_0059aca0

FUN_0059aca0 (0x0059aca0..0x0059ad39, 154 bytes) is an act 2 quest NPC
alert check, fastcall ECX quest record, EDX NPC class, three stack words
(ret 0xc) of which the second, the quest bits, is read. It answers 0 when
quest 0xc bit 0 is 1. For class 0x14b it answers 0 when bit 1 is 1; then
the data word (+0x18) +0x40 selects the test: 0 checks bit 7, 2 checks bit
8 and also needs data byte +0x46 non-zero, any other value answers 0. It
answers 1 when the selected bit is clear. For class 0xb1 with state +0xc
== 1, or class 0xc9 with state +0xc == 2, it answers 1 when bits 1 and 0
are both clear. Otherwise it answers 0. Bits are read with FUN_0065c310,
stubbed from the case and recorded with the bits pointer labelled.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
LIMIT = 4000
SEED = 751
NAME = "a2q4_npc_alert"

FUNC = 0x0059ACA0
QUEST_BIT = 0x0065C310


class Rig:
    def __init__(self, machine):
        self.machine = machine
        self.record = machine.alloc(0x100)
        self.data = machine.alloc(0x80)
        self.bits = machine.alloc(0x40)
        self.calls = []
        machine.w32(self.record + 0x18, self.data)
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
        return self.case["bits"].get(str(e.arg(2)), 0) if e.arg(1) == 0xC else 0


RIG = None


def setup(machine):
    global RIG
    RIG = Rig(machine)


def run_case(machine, case):
    rig = RIG
    rig.reset(case)
    snap = dict(case)
    m = machine
    m.mu.mem_write(rig.record + 0xC, bytes([snap["state"]]))
    m.mu.mem_write(rig.data + 0x40, (snap["word"] & 0xFFFF).to_bytes(2, "little"))
    m.mu.mem_write(rig.data + 0x46, bytes([snap["flag"]]))
    answer = m.call(FUNC, snap["arg0"], rig.bits, snap["arg2"], ecx=rig.record, edx=snap["npc"],
                    limit=LIMIT, require_return=True)
    return answer & 0xFF, list(rig.calls)


def model(case, npc_a=0x14B, word_two=2):
    calls = []

    def ask(index):
        calls.append(("bits", 0xC, index))
        return case["bits"].get(str(index), 0)

    if ask(0) == 1:
        return 0, calls
    npc = case["npc"]
    if npc == npc_a:
        if ask(1) == 1:
            return 0, calls
        if case["word"] == 0:
            bit = 7
        elif case["word"] == word_two:
            if case["flag"] == 0:
                return 0, calls
            bit = 8
        else:
            return 0, calls
        return (0 if ask(bit) else 1), calls
    if (npc == 0xB1 and case["state"] == 1) or (npc == 0xC9 and case["state"] == 2):
        if ask(1) != 0:
            return 0, calls
        return (0 if ask(0) else 1), calls
    return 0, calls


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "npc_a_0x14c":
        return model(case, npc_a=0x14C)
    if name == "word_three":
        return model(case, word_two=3)
    if name == "flag_ignored":
        return model(dict(case, flag=1))
    if name == "bit0_ignored":
        alt = dict(case, bits=dict(case["bits"], **{"0": 0}))
        return model(alt)
    raise ValueError(name)


MUTATIONS = {
    "npc_a_0x14c": "class 0x14c taken as class 0x14b",
    "word_three": "data word 3 treated like data word 2",
    "flag_ignored": "data byte +0x46 ignored for data word 2",
    "bit0_ignored": "quest 0xc bit 0 ignored",
}

BASE = {"npc": 0x14B, "state": 0, "word": 0, "flag": 0, "bits": {}, "arg0": 0x1111, "arg2": 0x2222}

FIXED_CASES = [
    dict(BASE),
    dict(BASE, bits={"7": 1}),
    dict(BASE, word=2),
    dict(BASE, word=2, flag=1),
    dict(BASE, word=2, flag=1, bits={"8": 1}),
    dict(BASE, word=1),
    dict(BASE, bits={"0": 1}),
    dict(BASE, bits={"1": 1}),
    dict(BASE, npc=0xB1, state=1),
    dict(BASE, npc=0xB1, state=2),
    dict(BASE, npc=0xC9, state=2),
    dict(BASE, npc=0xC9, state=2, bits={"1": 2}),
    dict(BASE, npc=0xC9, state=1),
    dict(BASE, npc=0x10),
]


def make_case(rng):
    return {"npc": rng.choice([0x14B, 0x14B, 0xB1, 0xC9, 0x10]), "state": rng.choice([0, 1, 2]),
            "word": rng.choice([0, 1, 2, 3]), "flag": rng.choice([0, 1]),
            "bits": {str(k): rng.choice([0, 0, 1, 2]) for k in (0, 1, 7, 8)},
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
