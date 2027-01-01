# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0058b870 (betrayal_alert) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python betrayal_alert.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_0058b870

FUN_0058b870 (0x0058b870..0x0058b8f2, 131 bytes) is fastcall: ECX the
quest record, EDX the NPC class, three stack words (RET 0xc) of which the
second, the quest bits, is read. It answers 1 in AL only for Anya
(0x200). With record state +0xc == 1, quest 0x25 bit 0 or bit 1 must be
set and the record's quest (+0xe0) bits 0 and 1 clear. Otherwise the
record's quest bit 0xd must be set and quest 0x26 bit 4 clear. Bits are
read with FUN_0065c310. Otherwise it answers 0.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
LIMIT = 20000
SEED = 705
NAME = "betrayal_alert"

FUNC = 0x0058B870
QUEST_BIT = 0x0065C310


class Rig:
    def __init__(self, machine):
        self.machine = machine
        self.case = None
        self.calls = []
        self.record = machine.alloc(0x100)
        self.bits = machine.alloc(0x40)
        machine.hook(QUEST_BIT, self._bit, 3)

    def _bit(self, engine):
        key = f"{engine.arg(1)}:{engine.arg(2)}"
        self.calls.append((engine.arg(0) == self.bits, engine.arg(1), engine.arg(2)))
        return self.case["bits"].get(key, 0)


RIG = None


def setup(machine):
    global RIG
    RIG = Rig(machine)


def run_case(machine, case):
    rig = RIG
    rig.case = case
    rig.calls = []
    machine.mu.mem_write(rig.record + 0xC, bytes([case["state"]]))
    machine.w32(rig.record + 0xE0, case["quest"])
    answer = machine.call(FUNC, 0x1111, rig.bits, 0x2222, ecx=rig.record, edx=case["npc"],
                          limit=LIMIT, require_return=True)
    return answer & 0xFF, rig.calls


def bit(case, quest, index):
    return case["bits"].get(f"{quest}:{index}", 0) != 0


def model(case, npc=0x200, other_bit=0xD):
    calls = []
    if case["npc"] != npc:
        return 0, calls
    q = case["quest"]

    def ask(quest, index):
        calls.append((True, quest, index))
        return bit(case, quest, index)

    if case["state"] == 1:
        a = ask(0x25, 0)
        b = False if a else ask(0x25, 1)
        if not (a or b):
            return 0, calls
        if ask(q, 0):
            return 0, calls
        if ask(q, 1):
            return 0, calls
        return 1, calls
    if not ask(q, other_bit):
        return 0, calls
    if ask(0x26, 4):
        return 0, calls
    return 1, calls


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "npc_is_0x201":
        return model(case, npc=0x201)
    if name == "other_bit_0xc":
        return model(case, other_bit=0xC)
    if name == "state_test_ignored":
        alt = dict(case, state=1)
        return model(alt)
    if name == "done_bits_ignored":
        if case["npc"] == 0x200 and case["state"] == 1:
            answer, calls = model(case)
            q = case["quest"]
            if (bit(case, 0x25, 0) or bit(case, 0x25, 1)) and (bit(case, q, 0) or bit(case, q, 1)):
                base = [(True, 0x25, 0)]
                if not bit(case, 0x25, 0):
                    base.append((True, 0x25, 1))
                base.append((True, q, 0))
                if not bit(case, q, 0):
                    base.append((True, q, 1))
                return 1, base
        return model(case)
    raise ValueError(name)


MUTATIONS = {
    "npc_is_0x201": "NPC 0x201 taken as Anya",
    "other_bit_0xc": "bit 0xc tested instead of bit 0xd",
    "state_test_ignored": "state +0xc ignored, always the state-1 branch",
    "done_bits_ignored": "state-1 branch ignores the quest's bits 0 and 1",
}

BASE = {"npc": 0x200, "state": 1, "quest": 0x26, "bits": {}}

FIXED_CASES = [
    dict(BASE, bits={"37:0": 1}),
    dict(BASE, bits={"37:1": 1}),
    dict(BASE),
    dict(BASE, bits={"37:0": 1, "38:0": 1}),
    dict(BASE, bits={"37:1": 1, "38:1": 1}),
    dict(BASE, npc=0x201, bits={"37:0": 1}),
    dict(BASE, state=0, bits={"38:13": 1}),
    dict(BASE, state=2, bits={"38:13": 1, "38:4": 1}),
    dict(BASE, state=0),
    dict(BASE, state=5, quest=0x27, bits={"39:13": 1}),
]


def make_case(rng):
    keys = ["37:0", "37:1", "38:0", "38:1", "38:4", "38:13", "38:12", "39:13"]
    return {"npc": rng.choice([0x200, 0x200, 0x200, 0x201]),
            "state": rng.choice([0, 1, 1, 2, 5]),
            "quest": rng.choice([0x26, 0x27]),
            "bits": {k: rng.choice([0, 1]) for k in keys}}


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
