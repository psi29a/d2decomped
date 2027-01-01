# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00591ed0 (quest_hdm_pickup) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python quest_hdm_pickup.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_00591ed0

FUN_00591ed0 (0x00591ed0..0x00591f68, 153 bytes) handles a quest item
pickup. ECX is the quest record and EDX is the event. It calls
FUN_00558110(event +0, event +0xc, 0x206d6468). When that is nonzero it
adds 1 to the record data dword +0x9c and sets data byte +0xa1 to 1.
It then calls FUN_006221a0(event +0xc), takes byte +0x6d of the unit at
event +0, and uses the pointer at the returned block +0x10 + 4*index as
the bits. With quest id at record +0xe0 it answers without change when
bit 0 or bit 0xf is set. Otherwise quest 3 bit 2 set stores byte +0xb = 1
and state +0xc = 2; else quest 3 bit 3 set stores state +0xc = 3 and
byte +0xb = 1. The callees are stubbed and recorded with pointer labels.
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
SEED = 749
NAME = "quest_hdm_pickup"

FUNC = 0x00591ED0
ITEM_CODE = 0x00558110
UNIT_BLOCK = 0x006221A0
QUEST_BIT = 0x0065C310


class Rig:
    def __init__(self, machine):
        self.machine = machine
        self.record = machine.alloc(0x100)
        self.data = machine.alloc(0xC0)
        self.event = machine.alloc(0x20)
        self.unit = machine.alloc(0x80)
        self.block = machine.alloc(0x40)
        self.bits = machine.alloc(0x40)
        self.calls = []
        machine.hook(ITEM_CODE, self._code, 1)
        machine.hook(UNIT_BLOCK, self._block, 1)
        machine.hook(QUEST_BIT, self._bit, 3)

    def reset(self, case):
        self.case = case
        self.calls = []

    def label(self, ptr):
        if ptr == 0:
            return "null"
        if ptr == self.unit:
            return "unit"
        if ptr == self.bits:
            return "bits"
        if ptr == self.event:
            return "event"
        if ptr == self.block:
            return "block"
        return "other"

    def _code(self, e):
        self.calls.append(("code", self.label(e.mu.reg_read(UC_X86_REG_ECX)),
                           self.label(e.mu.reg_read(UC_X86_REG_EDX)), e.arg(0)))
        return self.case["code"]

    def _block(self, e):
        self.calls.append(("block", self.label(e.arg(0))))
        return self.block

    def _bit(self, e):
        self.calls.append(("bit", self.label(e.arg(0)), e.arg(1), e.arg(2)))
        if e.arg(0) != self.bits:
            return 0
        key = f"{e.arg(1)}:{e.arg(2)}"
        return self.case["bits"].get(key, 0)


RIG = None


def setup(machine):
    global RIG
    RIG = Rig(machine)


def run_case(machine, case):
    rig = RIG
    rig.reset(case)
    snap = dict(case)
    machine.w32(rig.record + 0x18, rig.data)
    machine.w32(rig.record + 0xE0, snap["quest"])
    machine.mu.mem_write(rig.record + 0xB, bytes([snap["b"]]))
    machine.mu.mem_write(rig.record + 0xC, bytes([snap["state"]]))
    machine.w32(rig.data + 0x9C, snap["count"])
    machine.mu.mem_write(rig.data + 0xA1, bytes([snap["flag"]]))
    machine.w32(rig.event + 0, rig.unit)
    machine.w32(rig.event + 0xC, 0x5151)
    machine.mu.mem_write(rig.unit + 0x6D, bytes([snap["index"]]))
    machine.w32(rig.block + 0x10 + 4 * snap["index"], rig.bits)
    machine.call(FUNC, ecx=rig.record, edx=rig.event, limit=LIMIT, require_return=True)
    return {
        "count": machine.r32(rig.data + 0x9C),
        "flag": machine.read(rig.data + 0xA1, 1)[0],
        "b": machine.read(rig.record + 0xB, 1)[0],
        "state": machine.read(rig.record + 0xC, 1)[0],
        "calls": list(rig.calls),
    }


def model(case, code_value=0x206D6468, bit_two=2, use_index=True):
    calls = []
    count = case["count"]
    flag = case["flag"]
    b = case["b"]
    state = case["state"]
    calls.append(("code", "unit", "other", code_value))
    if case["code"] != 0:
        count = (count + 1) & 0xFFFFFFFF
        flag = 1
    calls.append(("block", "other"))
    quest = case["quest"]

    def ask(qid, bit):
        calls.append(("bit", "bits", qid, bit))
        return case["bits"].get(f"{qid}:{bit}", 0) != 0

    if ask(quest, 0) or ask(quest, 0xF):
        return {"count": count, "flag": flag, "b": b, "state": state, "calls": calls}
    if ask(3, bit_two):
        b = 1
        state = 2
    elif ask(3, 3):
        state = 3
        b = 1
    return {"count": count, "flag": flag, "b": b, "state": state, "calls": calls}


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "code_ignored":
        return model(dict(case, code=0))
    if name == "bit2_is_bit1":
        return model(case, bit_two=1)
    if name == "wrong_code":
        return model(case, code_value=0x206D6469)
    if name == "state_unchanged":
        out = model(case)
        out["state"] = case["state"]
        out["b"] = case["b"]
        return out
    raise ValueError(name)


MUTATIONS = {
    "code_ignored": "FUN_00558110 result ignored",
    "bit2_is_bit1": "quest 3 bit 1 tested instead of bit 2",
    "wrong_code": "item code 0x206d6469 used instead of 0x206d6468",
    "state_unchanged": "record bytes +0xb and +0xc left unchanged",
}

BASE = {"code": 1, "quest": 7, "index": 2, "count": 4, "flag": 0, "b": 0, "state": 1, "bits": {}}

FIXED_CASES = [
    dict(BASE),
    dict(BASE, code=0),
    dict(BASE, bits={"7:0": 1}),
    dict(BASE, bits={"7:15": 1}),
    dict(BASE, bits={"3:2": 1}),
    dict(BASE, bits={"3:3": 1}),
    dict(BASE, bits={"3:2": 1, "3:3": 1}),
    dict(BASE, bits={"7:0": 1, "3:2": 1}),
    dict(BASE, index=0, bits={"3:3": 1}),
    dict(BASE, count=0xFFFFFFFF, code=1),
]


def make_case(rng):
    bits = {}
    for key in ("7:0", "7:15", "3:2", "3:3", "3:1"):
        if rng.randrange(0, 3) == 0:
            bits[key] = 1
    return {"code": rng.choice([0, 1]), "quest": 7, "index": rng.randrange(0, 4),
            "count": rng.choice([0, 4, 9]), "flag": rng.choice([0, 1]),
            "b": rng.choice([0, 2]), "state": rng.choice([0, 1, 4]), "bits": bits}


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
