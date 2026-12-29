# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00588880 (wussie_portal_left) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python wussie_portal_left.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_00588880

FUN_00588880 (0x00588880..0x005888ca, 75 bytes) is fastcall with the game in
ECX and one stack word, a player unit (ret 4);
EAX is not a result. The quest record
FUN_00543640(game, 0x20) must be non-null with its byte +9 set. Then
FUN_00587fc0(record, player) gives the player's slot; a negative slot does
nothing. Otherwise the slot's counter at data +0x114 + 4 * slot grows by 1,
and when it is at least 5 the byte at data +0x108 + slot is set to 1.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
LIMIT = 2000
SEED = 583
NAME = "wussie_portal_left"

FUNC = 0x00588880
QUEST_RECORD = 0x00543640
SLOT_OF = 0x00587FC0


class Rig:
    def __init__(self, machine):
        self.case = None
        self.calls = []
        self.game = 0
        self.player = 0
        self.record = machine.alloc(0x20)
        self.data = machine.alloc(0x140)
        machine.hook(QUEST_RECORD, self._record, 0)
        machine.hook(SLOT_OF, self._slot, 0)

    def _record(self, e):
        self.calls.append(("record", e.mu.reg_read(UC_X86_REG_ECX) == self.game, e.mu.reg_read(UC_X86_REG_EDX)))
        return 0 if self.case["null_record"] else self.record

    def _slot(self, e):
        self.calls.append(("slot", e.mu.reg_read(UC_X86_REG_ECX) == self.record,
                           e.mu.reg_read(UC_X86_REG_EDX) == self.player))
        return self.case["slot"] & 0xFFFFFFFF


RIG = None


def setup(machine):
    global RIG
    RIG = Rig(machine)


def run_case(machine, case):
    rig = RIG
    rig.case = case
    rig.calls = []
    rig.game = machine.alloc(0x20)
    rig.player = machine.alloc(0x20)
    machine.mu.mem_write(rig.record + 9, bytes([case["flag9"]]))
    machine.w32(rig.record + 0x18, rig.data)
    machine.mu.mem_write(rig.data, bytes(0x140))
    machine.mu.mem_write(rig.data + 0x108, bytes(case.get("marks", [0, 0, 0, 0])))
    for i, v in enumerate(case["counts"]):
        machine.w32(rig.data + 0x114 + 4 * i, v)
    machine.call(FUNC, rig.player, ecx=rig.game, limit=LIMIT, require_return=True)
    counts = [machine.r32(rig.data + 0x114 + 4 * i) for i in range(4)]
    marks = list(machine.read(rig.data + 0x108, 4))
    return rig.calls, counts, marks


def model(case, quest=0x20, limit=5, step=1, increment_mark=False):
    calls = [("record", True, quest)]
    counts = list(case["counts"])
    marks = list(case.get("marks", [0, 0, 0, 0]))
    if not case["null_record"] and case["flag9"] != 0:
        calls.append(("slot", True, True))
        slot = case["slot"]
        if slot >= 0:
            counts[slot] = (counts[slot] + step) & 0xFFFFFFFF
            if counts[slot] >= limit:
                marks[slot] = (marks[slot] + 1) & 0xFF if increment_mark else 1
    return calls, counts, marks


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "quest_21":
        return model(case, quest=0x21)
    if name == "limit_4":
        return model(case, limit=4)
    if name == "step_2":
        return model(case, step=2)
    if name == "ignore_flag9":
        c = dict(case)
        c["flag9"] = 1
        return model(c)
    if name == "increment_mark":
        return model(case, increment_mark=True)
    raise ValueError(name)


MUTATIONS = {
    "quest_21": "quest record 0x21 looked up instead of 0x20",
    "limit_4": "mark set from a count of 4 instead of 5",
    "step_2": "counter raised by 2 instead of 1",
    "ignore_flag9": "record byte +9 not checked",
    "increment_mark": "mark incremented instead of set to 1",
}

FIXED_CASES = [
    {"null_record": True, "flag9": 1, "slot": 0, "counts": [0, 0, 0, 0]},
    {"null_record": False, "flag9": 0, "slot": 0, "counts": [4, 0, 0, 0]},
    {"null_record": False, "flag9": 1, "slot": -1, "counts": [4, 0, 0, 0]},
    {"null_record": False, "flag9": 1, "slot": 2, "counts": [0, 0, 3, 0]},
    {"null_record": False, "flag9": 1, "slot": 2, "counts": [0, 0, 4, 0]},
    {"null_record": False, "flag9": 1, "slot": 1, "counts": [0, 9, 0, 0]},
    {"null_record": False, "flag9": 2, "slot": 3, "counts": [0, 0, 0, 0]},
    {"null_record": False, "flag9": 1, "slot": 0, "counts": [5, 0, 0, 0], "marks": [1, 0, 0, 0]},
    {"null_record": False, "flag9": 1, "slot": 1, "counts": [0, 1, 0, 0], "marks": [1, 2, 3, 4]},
]


def make_case(rng):
    return {"null_record": rng.random() < 0.2, "flag9": rng.choice([0, 1, 1]), "slot": rng.choice([-1, 0, 1, 2, 3]),
            "counts": [rng.choice([0, 2, 3, 4, 5, 6]) for _ in range(4)]}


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
