# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00586ce0 (a5q4_log_state) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python a5q4_log_state.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_00586ce0

FUN_00586ce0 (0x00586ce0..0x00586d77, 152 bytes) picks the act 5 quest 4
log state, ECX the quest record, three stack words (ret 0xc): unused, the
quest bits and an output byte. It clears the output and always answers 1.
When quest 0x23 bit 1 or bit 0xd is set, the output is 4 when bit 5 of the
record's quest (+0xe0) is set, else 3. When record byte +9 is 0, or quest
0x23 bit 0 is set, the output stays 0. When quest 0x23 bit 0xe is set the
output is 0xc. When record state +0xc is at least 5 the output stays 0.
Otherwise the output is record byte +0xb. Bits are read with FUN_0065c310,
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
SEED = 746
NAME = "a5q4_log_state"

FUNC = 0x00586CE0
QUEST_BIT = 0x0065C310


class Rig:
    def __init__(self, machine):
        self.machine = machine
        self.record = machine.alloc(0x100)
        self.bits = machine.alloc(0x40)
        self.out = machine.alloc(4)
        self.calls = []
        machine.hook(QUEST_BIT, self._bit, 3)

    def reset(self, case):
        self.case = case
        self.calls = []

    def label(self, ptr):
        if ptr == 0:
            return "null"
        if ptr == self.bits:
            return "bits"
        return "other"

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
    snapshot = dict(case)
    m = machine
    m.mu.mem_write(rig.record + 9, bytes([snapshot["open"]]))
    m.mu.mem_write(rig.record + 0xB, bytes([snapshot["log"]]))
    m.mu.mem_write(rig.record + 0xC, bytes([snapshot["state"]]))
    m.w32(rig.record + 0xE0, snapshot["quest"])
    m.mu.mem_write(rig.out, b"\xee")
    answer = m.call(FUNC, 0x1111, rig.bits, rig.out, ecx=rig.record, limit=LIMIT, require_return=True)
    return answer & 0xFF, m.read(rig.out, 1)[0], list(rig.calls)


def model(case, late_bit=0xE, done_state=5, reward_bit=5):
    calls = []
    out = 0

    def ask(quest, index):
        calls.append(("bits", quest, index))
        return case["bits"].get(f"{quest}:{index}", 0) != 0

    early1 = ask(0x23, 1)
    early2 = False if early1 else ask(0x23, 0xD)
    if early1 or early2:
        return 1, (4 if ask(case["quest"], reward_bit) else 3), calls
    if case["open"] == 0:
        return 1, out, calls
    if ask(0x23, 0):
        return 1, out, calls
    if ask(0x23, late_bit):
        return 1, 0xC, calls
    if case["state"] >= done_state:
        return 1, out, calls
    return 1, case["log"], calls


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "late_bit_0xf":
        return model(case, late_bit=0xF)
    if name == "done_state_4":
        return model(case, done_state=4)
    if name == "reward_bit_4":
        return model(case, reward_bit=4)
    if name == "open_ignored":
        return model(dict(case, open=1))
    raise ValueError(name)


MUTATIONS = {
    "late_bit_0xf": "bit 0xf tested instead of bit 0xe",
    "done_state_4": "state 4 treated as finished",
    "reward_bit_4": "bit 4 of the record quest tested instead of bit 5",
    "open_ignored": "closed record byte +9 ignored",
}

BASE = {"open": 1, "log": 7, "state": 1, "quest": 0x23, "bits": {}}

FIXED_CASES = [
    dict(BASE),
    dict(BASE, bits={"35:1": 1}),
    dict(BASE, bits={"35:13": 1, "35:5": 1}),
    dict(BASE, bits={"35:1": 1}, quest=0x24),
    dict(BASE, open=0),
    dict(BASE, bits={"35:0": 1}),
    dict(BASE, bits={"35:14": 1}),
    dict(BASE, state=5),
    dict(BASE, state=4),
    dict(BASE, bits={"35:15": 1}),
]


def make_case(rng):
    keys = ["35:0", "35:1", "35:5", "35:13", "35:14", "35:15", "36:5"]
    return {"open": rng.choice([0, 1, 1]), "log": rng.randrange(256), "state": rng.randrange(7),
            "quest": rng.choice([0x23, 0x24]), "bits": {k: rng.choice([0, 0, 1]) for k in keys}}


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
