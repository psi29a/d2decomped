# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0058af00 (betrayal_log_state) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python betrayal_log_state.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_0058af00

FUN_0058af00 (0x0058af00..0x0058af8a, 139 bytes) picks the betrayal quest
log state, ECX the quest record, three stack words (ret 0xc): unused, the
quest bits and an output byte. It clears the output and always answers 1.
When quest 0x26 bit 0 is set the output stays 0. When bit 1 or bit 0xd is
set the output is 4, or 5 when bit 4 is set. When record byte +9 is 0 the
output stays 0. When bit 0xe is set the output is 0xc. When record state
+0xc is at least 4 the output stays 0. Otherwise the output is record byte
+0xb. Bits are read with FUN_0065c310, stubbed from the case.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
LIMIT = 4000
SEED = 722
NAME = "betrayal_log_state"

FUNC = 0x0058AF00
QUEST_BIT = 0x0065C310


class Rig:
    def __init__(self, machine):
        self.machine = machine
        self.case = None
        self.calls = []
        self.record = machine.alloc(0x20)
        self.bits = machine.alloc(0x40)
        self.out = machine.alloc(4)
        machine.hook(QUEST_BIT, self._bit, 3)

    def reset(self, case):
        self.case = case
        self.calls = []

    def _bit(self, e):
        self.calls.append((e.arg(0) == self.bits, e.arg(1), e.arg(2)))
        return self.case["bits"].get(str(e.arg(2)), 0) if e.arg(1) == 0x26 else 0


RIG = None


def setup(machine):
    global RIG
    RIG = Rig(machine)


def run_case(machine, case):
    rig = RIG
    rig.reset(case)
    m = machine
    m.mu.mem_write(rig.record + 9, bytes([case["open"]]))
    m.mu.mem_write(rig.record + 0xB, bytes([case["log"]]))
    m.mu.mem_write(rig.record + 0xC, bytes([case["state"]]))
    m.mu.mem_write(rig.out, b"\xee")
    answer = m.call(FUNC, 0x1111, rig.bits, rig.out, ecx=rig.record, limit=LIMIT, require_return=True)
    return answer & 0xFF, m.read(rig.out, 1)[0], list(rig.calls)


def model(case, late_bit=0xE, done_state=4):
    calls = []
    out = 0

    def ask(index):
        calls.append((True, 0x26, index))
        return case["bits"].get(str(index), 0) != 0

    if ask(0):
        return 1, out, calls
    if ask(1) or ask(0xD):
        calls.append((True, 0x26, 4))
        return 1, 4 + (1 if case["bits"].get("4", 0) else 0), calls
    if case["open"] == 0:
        return 1, out, calls
    if ask(late_bit):
        return 1, 0xC, calls
    if case["state"] >= done_state:
        return 1, out, calls
    return 1, case["log"], calls


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "late_bit_0xf":
        return model(case, late_bit=0xF)
    if name == "done_state_5":
        return model(case, done_state=5)
    if name == "open_ignored":
        return model(dict(case, open=1))
    if name == "bit4_ignored":
        answer, out, calls = model(case)
        if out in (4, 5):
            out = 4
        return answer, out, calls
    raise ValueError(name)


MUTATIONS = {
    "late_bit_0xf": "bit 0xf tested instead of bit 0xe",
    "done_state_5": "state 4 still copies record byte +0xb",
    "open_ignored": "closed record byte +9 ignored",
    "bit4_ignored": "bit 4 not added to the output 4",
}

FIXED_CASES = [
    {"open": 1, "log": 7, "state": 1, "bits": {"0": 1}},
    {"open": 1, "log": 7, "state": 1, "bits": {"1": 1}},
    {"open": 1, "log": 7, "state": 1, "bits": {"13": 1, "4": 1}},
    {"open": 0, "log": 7, "state": 1, "bits": {}},
    {"open": 1, "log": 7, "state": 1, "bits": {"14": 1}},
    {"open": 1, "log": 7, "state": 4, "bits": {}},
    {"open": 1, "log": 7, "state": 3, "bits": {}},
    {"open": 1, "log": 9, "state": 0, "bits": {"15": 1}},
]


def make_case(rng):
    return {"open": rng.choice([0, 1, 1]), "log": rng.randrange(256), "state": rng.randrange(7),
            "bits": {str(k): rng.choice([0, 0, 1]) for k in (0, 1, 4, 13, 14, 15)}}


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
