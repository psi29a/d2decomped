# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_005b6b70 (seal_infector_operate) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python seal_infector_operate.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_005b6b70

FUN_005b6b70 (0x005b6b70..0x005b6bb8, 73 bytes) takes the operate context in
ECX (game at +0, seal unit at +4) and returns 0. When the seal unit is
non-null and its mode at +0x10 is non-zero it does nothing. Otherwise the
quest record FUN_00543640(game, 0x17) must be non-null; then unit_pos
FUN_00620870(seal, data + 0x24) writes the seal position into the record data
(+0x18), data +0x28 is lowered by 0x34 and data +0x24 by 0xc, and
FUN_005b6ad0 runs with EBX the context, ESI data + 0x24 and EDI 1.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_EBX, UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EDI, UC_X86_REG_ESI

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
LIMIT = 4000
SEED = 580
NAME = "seal_infector_operate"

FUNC = 0x005B6B70
QUEST_RECORD = 0x00543640
UNIT_POS = 0x00620870
SPAWN = 0x005B6AD0
SENT = 0x55555555


class Rig:
    def __init__(self, machine):
        self.case = None
        self.calls = []
        self.game = 0
        self.seal = 0
        self.record = machine.alloc(0x20)
        self.data = machine.alloc(0x40)
        machine.hook(QUEST_RECORD, self._record, 0)
        machine.hook(UNIT_POS, self._pos, 2)
        machine.hook(SPAWN, self._spawn, 0)

    def _record(self, e):
        self.calls.append(("record", e.mu.reg_read(UC_X86_REG_ECX) == self.game, e.mu.reg_read(UC_X86_REG_EDX)))
        return 0 if self.case["null_record"] else self.record

    def _pos(self, e):
        self.calls.append(("unit_pos", e.arg(0) == self.seal, e.arg(1) == self.data + 0x24))
        e.w32(e.arg(1), self.case["x"])
        e.w32(e.arg(1) + 4, self.case["y"])
        return 0

    def _spawn(self, e):
        self.calls.append(("spawn", e.mu.reg_read(UC_X86_REG_EBX) == self.ctx,
                           e.mu.reg_read(UC_X86_REG_ESI) == self.data + 0x24,
                           e.mu.reg_read(UC_X86_REG_EDI),
                           e.r32(self.data + 0x24), e.r32(self.data + 0x28)))
        return 0


RIG = None


def setup(machine):
    global RIG
    RIG = Rig(machine)


def run_case(machine, case):
    rig = RIG
    rig.case = case
    rig.calls = []
    rig.ctx = machine.alloc(0x10)
    rig.game = machine.alloc(0x20)
    rig.seal = machine.alloc(0x20)
    machine.w32(rig.ctx, rig.game)
    machine.w32(rig.ctx + 4, 0 if case["null_seal"] else rig.seal)
    machine.w32(rig.seal + 0x10, case["mode"])
    machine.w32(rig.record + 0x18, rig.data)
    for off in range(0x20, 0x30, 4):
        machine.w32(rig.data + off, SENT)
    eax = machine.call(FUNC, ecx=rig.ctx, limit=LIMIT, require_return=True)
    mem = [machine.r32(rig.data + off) for off in range(0x20, 0x30, 4)]
    return eax, rig.calls, mem


def model(case, quest=0x17, dx=0xC, dy=0x34, edi=1, skip_mode=True):
    calls = []
    mem = [SENT, SENT, SENT, SENT]
    active = not (skip_mode and not case["null_seal"] and case["mode"] != 0)
    if active:
        calls.append(("record", True, quest))
        if not case["null_record"]:
            calls.append(("unit_pos", not case["null_seal"], True))
            x = (case["x"] - dx) & 0xFFFFFFFF
            y = (case["y"] - dy) & 0xFFFFFFFF
            mem = [SENT, x, y, SENT]
            calls.append(("spawn", True, True, edi, x, y))
    return 0, calls, mem


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "quest_16":
        return model(case, quest=0x16)
    if name == "dx_10":
        return model(case, dx=0x10)
    if name == "dy_30":
        return model(case, dy=0x30)
    if name == "edi_0":
        return model(case, edi=0)
    if name == "ignore_mode":
        return model(case, skip_mode=False)
    raise ValueError(name)


MUTATIONS = {
    "quest_16": "quest record 0x16 looked up instead of 0x17",
    "dx_10": "x lowered by 0x10 instead of 0xc",
    "dy_30": "y lowered by 0x30 instead of 0x34",
    "edi_0": "EDI 0 passed to the spawn instead of 1",
    "ignore_mode": "seal mode at +0x10 not checked",
}

FIXED_CASES = [
    {"null_seal": False, "mode": 0, "null_record": False, "x": 100, "y": 200},
    {"null_seal": False, "mode": 1, "null_record": False, "x": 100, "y": 200},
    {"null_seal": False, "mode": 0, "null_record": True, "x": 5, "y": 6},
    {"null_seal": True, "mode": 0, "null_record": False, "x": 0, "y": 0},
    {"null_seal": False, "mode": 0, "null_record": False, "x": 3, "y": 0x10},
    {"null_seal": True, "mode": 0, "null_record": True, "x": 1, "y": 1},
]


def make_case(rng):
    return {"null_seal": rng.random() < 0.2, "mode": rng.choice([0, 0, 0, 1, 2]),
            "null_record": rng.random() < 0.25, "x": rng.randrange(0, 0x1000), "y": rng.randrange(0, 0x1000)}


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
