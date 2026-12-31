# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0059c6c0 (seven_tombs_mark) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python seven_tombs_mark.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_0059c6c0

FUN_0059c6c0 (0x0059c6c0..0x0059c707, 72 bytes) takes the quest context in
ECX, the player unit in EDX and one unread stack word (ret 4), and returns 0.
player_data FUN_006221a0(EDX) gives the player data, whose quest bits for the
difficulty byte at context +0x6d are the pointer at +0x10 + 4 * difficulty.
When quest bit FUN_0065c310(bits, 0xe, 0) is not 1, the quest record
FUN_00543640(context, 0xd) is non-null and its state byte at +0xc is at least
2, quest bit FUN_0065c360(bits, 0xe, 2) is set. SevenTombsQuest::mark.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
LIMIT = 4000
SEED = 577
NAME = "seven_tombs_mark"

FUNC = 0x0059C6C0
PLAYER_DATA = 0x006221A0
BIT_GET = 0x0065C310
QUEST_RECORD = 0x00543640
BIT_SET = 0x0065C360


class Rig:
    def __init__(self, machine):
        self.case = None
        self.calls = []
        self.ctx = 0
        self.unit = 0
        self.pdata = machine.alloc(0x40)
        self.bits = [machine.alloc(0x10) for _ in range(3)]
        for d in range(3):
            machine.w32(self.pdata + 0x10 + 4 * d, self.bits[d])
        self.record = machine.alloc(0x20)
        machine.hook(PLAYER_DATA, self._player_data, 1)
        machine.hook(BIT_GET, self._bit_get, 3)
        machine.hook(QUEST_RECORD, self._record, 0)
        machine.hook(BIT_SET, self._bit_set, 3)

    def _which(self, p):
        return ("quest bits", self.bits.index(p)) if p in self.bits else p

    def _player_data(self, e):
        self.calls.append(("player_data", e.arg(0) == self.unit))
        return self.pdata

    def _bit_get(self, e):
        self.calls.append(("bit_get", self._which(e.arg(0)), e.arg(1), e.arg(2)))
        return self.case["bit0"]

    def _record(self, e):
        self.calls.append(("record", e.mu.reg_read(UC_X86_REG_ECX) == self.ctx, e.mu.reg_read(UC_X86_REG_EDX)))
        return 0 if self.case["null_record"] else self.record

    def _bit_set(self, e):
        self.calls.append(("bit_set", self._which(e.arg(0)), e.arg(1), e.arg(2)))
        return 0


RIG = None


def setup(machine):
    global RIG
    RIG = Rig(machine)


def run_case(machine, case):
    rig = RIG
    rig.case = case
    rig.calls = []
    rig.ctx = machine.alloc(0x80)
    rig.unit = machine.alloc(0x20)
    machine.mu.mem_write(rig.ctx + 0x6D, bytes([case["diff"]]))
    machine.mu.mem_write(rig.record + 0x0C, bytes([case["state"] & 0xFF]))
    eax = machine.call(FUNC, case["stack"], ecx=rig.ctx, edx=rig.unit, limit=LIMIT, require_return=True)
    return eax, rig.calls


def model(case, bit_quest=0xE, rec_quest=0xD, set_bit=2, min_state=2, done_value=1):
    calls = [("player_data", True), ("bit_get", ("quest bits", case["diff"]), bit_quest, 0)]
    if case["bit0"] != done_value:
        calls.append(("record", True, rec_quest))
        if not case["null_record"] and case["state"] >= min_state:
            calls.append(("bit_set", ("quest bits", case["diff"]), bit_quest, set_bit))
    return 0, calls


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "quest_0d_bit":
        return model(case, bit_quest=0xD)
    if name == "record_0e":
        return model(case, rec_quest=0xE)
    if name == "set_bit_1":
        return model(case, set_bit=1)
    if name == "state_above_0":
        return model(case, min_state=1)
    if name == "bit0_zero_done":
        return model(case, done_value=0)
    raise ValueError(name)


MUTATIONS = {
    "quest_0d_bit": "quest word 0xd read instead of 0xe",
    "record_0e": "quest record 0xe looked up instead of 0xd",
    "set_bit_1": "bit 1 set instead of bit 2",
    "state_above_0": "state byte compared against 1 instead of 2",
    "bit0_zero_done": "bit 0 treated as done when 0",
}

FIXED_CASES = [
    {"diff": 0, "bit0": 0, "null_record": False, "state": 2, "stack": 1},
    {"diff": 1, "bit0": 1, "null_record": False, "state": 5, "stack": 2},
    {"diff": 2, "bit0": 0, "null_record": True, "state": 5, "stack": 3},
    {"diff": 0, "bit0": 0, "null_record": False, "state": 1, "stack": 4},
    {"diff": 2, "bit0": 2, "null_record": False, "state": 0xFF, "stack": 5},
    {"diff": 1, "bit0": 0, "null_record": False, "state": 0x80, "stack": 6},
]


def make_case(rng):
    return {"diff": rng.randrange(0, 3), "bit0": rng.choice([0, 0, 1, 2]), "null_record": rng.random() < 0.25,
            "state": rng.choice([0, 1, 2, 3, 6, 0xFF]), "stack": rng.randrange(0, 100)}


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
            if not any(mutated_predict(mname, c) != a for c, a in zip(cases, results, strict=True)):
                fails.append(f"mutant escaped: {mname} ({desc})")

    if fails:
        for line in fails:
            print("FAIL:", line)
        raise SystemExit(1)
    print(f"PASS: {NAME} ({len(cases)} cases, {len(MUTATIONS)} mutants)")


if __name__ == "__main__":
    main()
