# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_005b8660 (sewer_stairs_init) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python sewer_stairs_init.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_005b8660

FUN_005b8660 (0x005b8660..0x005b86ac, 77 bytes) takes the operate context in
ECX (game at +0, stairs unit at +4). The quest record FUN_00543640(game,
0x10) must be non-null. Its data (+0x18) gets byte +0 set to 1 and dword +4
set to the stairs unit id (+0xc, or -1 for a null unit). When the record
byte +9 is 0, FUN_00624690(stairs, 2) sets the mode; otherwise
FUN_00624690(stairs, data +8) does.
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
SEED = 587
NAME = "sewer_stairs_init"

FUNC = 0x005B8660
QUEST_RECORD = 0x00543640
SET_MODE = 0x00624690
SENT = 0x77777777


class Rig:
    def __init__(self, machine):
        self.case = None
        self.calls = []
        self.game = 0
        self.stairs = 0
        self.record = machine.alloc(0x20)
        self.data = machine.alloc(0x10)
        machine.hook(QUEST_RECORD, self._record, 0)
        machine.hook(SET_MODE, self._mode, 2)

    def _record(self, e):
        self.calls.append(("record", e.mu.reg_read(UC_X86_REG_ECX) == self.game, e.mu.reg_read(UC_X86_REG_EDX)))
        return 0 if self.case["null_record"] else self.record

    def _mode(self, e):
        self.calls.append(("mode", e.arg(0) != 0 and e.arg(0) == self.stairs, e.arg(1), self.data_state()))

    def data_state(self):
        return None


RIG = None


def setup(machine):
    global RIG
    RIG = Rig(machine)


def run_case(machine, case):
    rig = RIG
    rig.case = case
    rig.calls = []
    ctx = machine.alloc(0x10)
    rig.game = machine.alloc(0x20)
    rig.stairs = 0 if case["null_stairs"] else machine.alloc(0x20)
    if rig.stairs:
        machine.w32(rig.stairs + 0x0C, case["uid"])
    machine.w32(ctx, rig.game)
    machine.w32(ctx + 4, rig.stairs)
    machine.w32(rig.record + 0x18, rig.data)
    machine.mu.mem_write(rig.record + 9, bytes([case["flag9"]]))
    machine.mu.mem_write(rig.data, bytes([0xEE]) + b"\0" * 15)
    machine.w32(rig.data + 4, SENT)
    machine.w32(rig.data + 8, case["mode8"])
    machine.call(FUNC, ecx=ctx, limit=LIMIT, require_return=True)
    data = [machine.read(rig.data, 1)[0], machine.r32(rig.data + 4)]
    return rig.calls, data


def model(case, quest=0x10, closed_mode=2, null_id=0xFFFFFFFF):
    calls = [("record", True, quest)]
    if case["null_record"]:
        return calls, [0xEE, SENT]
    uid = null_id if case["null_stairs"] else case["uid"]
    mode = closed_mode if case["flag9"] == 0 else case["mode8"]
    calls.append(("mode", not case["null_stairs"], mode, None))
    return calls, [1, uid]


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "quest_11":
        return model(case, quest=0x11)
    if name == "closed_mode_1":
        return model(case, closed_mode=1)
    if name == "null_id_0":
        return model(case, null_id=0)
    if name == "flag_inverted":
        c = dict(case)
        c["flag9"] = 0 if case["flag9"] else 1
        return model(c)
    raise ValueError(name)


MUTATIONS = {
    "quest_11": "quest record 0x11 looked up instead of 0x10",
    "closed_mode_1": "mode 1 set instead of 2 when byte +9 is 0",
    "null_id_0": "null stairs unit stored as id 0 instead of -1",
    "flag_inverted": "record byte +9 tested the other way",
}

FIXED_CASES = [
    {"null_record": True, "null_stairs": False, "uid": 5, "flag9": 0, "mode8": 7},
    {"null_record": False, "null_stairs": False, "uid": 5, "flag9": 0, "mode8": 7},
    {"null_record": False, "null_stairs": False, "uid": 5, "flag9": 1, "mode8": 7},
    {"null_record": False, "null_stairs": True, "uid": 0, "flag9": 1, "mode8": 3},
    {"null_record": False, "null_stairs": True, "uid": 0, "flag9": 0, "mode8": 3},
]


def make_case(rng):
    return {"null_record": rng.random() < 0.2, "null_stairs": rng.random() < 0.25,
            "uid": rng.randrange(0, 0x100000000), "flag9": rng.choice([0, 1, 2]), "mode8": rng.randrange(0, 10)}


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
