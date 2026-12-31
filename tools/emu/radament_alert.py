# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00598910 (radament_alert) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python radament_alert.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_00598910

FUN_00598910 (0x00598910..0x00598978, 105 bytes) is fastcall with the quest
record in ECX and the NPC class in EDX, plus three stack words (ret 0xc);
the quest bits are the second stack word [ebp+0xc]. It answers 1 in AL only
for Atma (class 176) when quest bit FUN_0065c310(bits, record +0xe0, 0)
is not 1 and either the record is open (byte +9 != 0) and in state 1 with bit 15 clear, or bit 1 set.
Otherwise it answers 0.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
LIMIT = 2000
SEED = 651
NAME = "radament_alert"

FUNC = 0x00598910
QUEST_BIT = 0x0065C310
NPC = 176
MID_BIT = 15
OPEN_VALUE = 1


class Rig:
    def __init__(self, machine):
        self.case = None
        self.calls = []
        self.bits = 0
        self.quest = 0
        machine.hook(QUEST_BIT, self._bit, 3)

    def _bit(self, engine):
        bit = engine.arg(2)
        self.calls.append((engine.arg(0) == self.bits, engine.arg(1), bit))
        return 1 if bit in self.case["set_bits"] else 0


RIG = None


def setup(machine):
    global RIG
    RIG = Rig(machine)


def run_case(machine, case):
    rig = RIG
    rig.case = case
    rig.calls = []
    record = machine.alloc(0x100)
    rig.bits = machine.alloc(0x20)
    rig.quest = case["quest"]
    machine.w32(record + 0xE0, case["quest"])
    machine.mu.mem_write(record + 9, bytes([case["open"]]))
    machine.mu.mem_write(record + 0xC, bytes([case["state"]]))
    answer = machine.call(FUNC, 0x1111, rig.bits, 0x2222, ecx=record, edx=case["npc"], limit=LIMIT,
                          require_return=True)
    return answer & 0xFF, rig.calls


def model(case, npc=NPC, mid=MID_BIT, open_value=OPEN_VALUE):
    calls = []
    if case["npc"] != npc:
        return 0, calls
    quest = case["quest"]
    calls.append((True, quest, 0))
    if 0 in case["set_bits"]:
        return 0, calls
    if case["open"] != 0 and case["state"] == 1:
        calls.append((True, quest, mid))
        if mid not in case["set_bits"]:
            return 1, calls
    calls.append((True, quest, 1))
    if 1 in case["set_bits"]:
        return 1, calls
    return 0, calls


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "npc_plus_1":
        return model(case, npc=NPC + 1)
    if name == "mid_bit_plus_1":
        return model(case, mid=MID_BIT + 1)
    if name == "open_flipped":
        altered = dict(case)
        altered["open"] = 0 if case["open"] != 0 else 1
        return model(altered)
    if name == "done_bit_ignored":
        altered = dict(case)
        altered["set_bits"] = [bit for bit in case["set_bits"] if bit != 0]
        return model(altered)
    raise ValueError(name)


MUTATIONS = {
    "npc_plus_1": "next NPC class accepted",
    "mid_bit_plus_1": "wrong quest bit tested for the pending state",
    "open_flipped": "record byte +9 tested for zero instead of non-zero",
    "done_bit_ignored": "quest bit 0 (done) not checked",
}

FIXED_CASES = [
    {"npc": NPC + 1, "quest": 1, "open": OPEN_VALUE, "state": 1, "set_bits": []},
    {"npc": NPC, "quest": 1, "open": OPEN_VALUE, "state": 1, "set_bits": []},
    {"npc": NPC, "quest": 1, "open": OPEN_VALUE, "state": 1, "set_bits": [MID_BIT]},
    {"npc": NPC, "quest": 1, "open": OPEN_VALUE, "state": 1, "set_bits": [MID_BIT, 1]},
    {"npc": NPC, "quest": 1, "open": OPEN_VALUE, "state": 1, "set_bits": [0]},
    {"npc": NPC, "quest": 1, "open": 1 - OPEN_VALUE, "state": 1, "set_bits": []},
    {"npc": NPC, "quest": 1, "open": 1 - OPEN_VALUE, "state": 1, "set_bits": [1]},
    {"npc": NPC, "quest": 1, "open": OPEN_VALUE, "state": 2, "set_bits": []},
    {"npc": NPC, "quest": 1, "open": OPEN_VALUE, "state": 2, "set_bits": [1]},
    {"npc": NPC, "quest": 7, "open": OPEN_VALUE, "state": 1, "set_bits": [MID_BIT + 1]},
]


def make_case(rng):
    return {"npc": rng.choice([NPC, NPC, NPC, NPC + 1, 0x93]), "quest": rng.choice([1, 7, 0xF]),
            "open": rng.choice([0, 1, 2]), "state": rng.choice([0, 1, 1, 2]),
            "set_bits": rng.sample([0, 1, MID_BIT, MID_BIT + 1], rng.randrange(0, 3))}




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
