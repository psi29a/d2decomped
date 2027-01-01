# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0058e2b0 (a5q5_class_alert) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python a5q5_class_alert.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_0058e2b0

FUN_0058e2b0 (0x0058e2b0..0x0058e356, 169 bytes) is an act 5 quest alert
check, fastcall ECX quest record, EDX class, three stack words (ret 0xc)
of which the second is the quest bits. For class 0x219, 0x21a or 0x21b it
looks up record 0x23 with FUN_00543640(record +4, 0x23). It answers 1
when that record exists, its data byte +0x48 is nonzero, its data dword
+0x44 is 0, the quest record state +0xc is 1, and the quest record data
byte +0x90 is 0. Otherwise it answers 0 when quest 0x28 bit 0 is clear.
For the classes below it answers 1 when the listed quest 0x28 bits are
clear, and 0 when any of them is set: 0x1ff bit 4, 0x200 bit 9, 0x201
bit 6, 0x203 bit 8, 0x208 bits 0xa and 5, 0x209 bit 7. Classes 0x202 and
0x204 through 0x207, and any other class, answer 0. The callees are
stubbed and recorded with pointer labels.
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
SEED = 777
NAME = "a5q5_class_alert"

FUNC = 0x0058E2B0
QUEST_RECORD = 0x00543640
QUEST_BIT = 0x0065C310

NEED = {
    0x1FF: (4,),
    0x200: (9,),
    0x201: (6,),
    0x203: (8,),
    0x208: (0xA, 5),
    0x209: (7,),
}


class Rig:
    def __init__(self, machine):
        self.machine = machine
        self.record = machine.alloc(0x40)
        self.game = machine.alloc(0x20)
        self.data = machine.alloc(0xC0)
        self.found = machine.alloc(0x40)
        self.found_data = machine.alloc(0x60)
        self.bits = machine.alloc(0x40)
        self.event = machine.alloc(0x10)
        self.calls = []
        machine.hook(QUEST_RECORD, self._record, 0)
        machine.hook(QUEST_BIT, self._bit, 3)

    def reset(self, case):
        self.case = case
        self.calls = []

    def label(self, ptr):
        if ptr == 0:
            return "null"
        if ptr == self.bits:
            return "bits"
        if ptr == self.game:
            return "game"
        if ptr == self.found:
            return "record23"
        if ptr == self.event:
            return "event"
        return "other"

    def _record(self, e):
        self.calls.append(("record", self.label(e.mu.reg_read(UC_X86_REG_ECX)),
                           e.mu.reg_read(UC_X86_REG_EDX)))
        return self.found if self.case["found"] else 0

    def _bit(self, e):
        self.calls.append(("bit", self.label(e.arg(0)), e.arg(1), e.arg(2)))
        if e.arg(1) != 0x28:
            return 0
        return self.case["bits"].get(str(e.arg(2)), 0)


RIG = None


def setup(machine):
    global RIG
    RIG = Rig(machine)


def run_case(machine, case):
    rig = RIG
    rig.reset(case)
    snap = dict(case)
    machine.w32(rig.record + 4, rig.game)
    machine.w32(rig.record + 0x18, rig.data)
    machine.mu.mem_write(rig.record + 0xC, bytes([snap["state"]]))
    machine.mu.mem_write(rig.data + 0x90, bytes([snap["own90"]]))
    machine.w32(rig.found + 0x18, rig.found_data)
    machine.mu.mem_write(rig.found_data + 0x48, bytes([snap["b48"]]))
    machine.w32(rig.found_data + 0x44, snap["d44"])
    answer = machine.call(FUNC, rig.event, rig.bits, snap["arg2"], ecx=rig.record, edx=snap["cls"],
                          limit=LIMIT, require_return=True)
    return answer & 0xFF, list(rig.calls)


def model(case, special=(0x219, 0x21A, 0x21B), need=None, bit0=0):
    need = NEED if need is None else need
    calls = []
    cls = case["cls"]
    if cls in special:
        calls.append(("record", "game", 0x23))
        if (case["found"] and case["b48"] != 0 and case["d44"] == 0
                and case["state"] == 1 and case["own90"] == 0):
            return 1, calls

    def ask(index):
        calls.append(("bit", "bits", 0x28, index))
        return case["bits"].get(str(index), 0) != 0

    if not ask(bit0):
        return 0, calls
    if cls not in need:
        return 0, calls
    for index in need[cls]:
        if ask(index):
            return 0, calls
    return 1, calls


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "special_without_21b":
        return model(case, special=(0x219, 0x21A))
    if name == "class_208_bit_6":
        alt = dict(NEED)
        alt[0x208] = (0xA, 6)
        return model(case, need=alt)
    if name == "bit0_is_bit1":
        return model(case, bit0=1)
    if name == "always_zero":
        _, calls = model(case)
        return 0, calls
    raise ValueError(name)


MUTATIONS = {
    "special_without_21b": "class 0x21b not given the record 0x23 shortcut",
    "class_208_bit_6": "class 0x208 tests bit 6 instead of bit 5",
    "bit0_is_bit1": "quest 0x28 bit 1 required instead of bit 0",
    "always_zero": "always answers 0",
}

BASE = {"cls": 0x1FF, "state": 1, "own90": 0, "found": 1, "b48": 1, "d44": 0,
        "bits": {"0": 1}, "arg2": 0x3333}

FIXED_CASES = [
    dict(BASE),
    dict(BASE, bits={}),
    dict(BASE, bits={"0": 1, "4": 1}),
    dict(BASE, cls=0x200, bits={"0": 1}),
    dict(BASE, cls=0x200, bits={"0": 1, "9": 1}),
    dict(BASE, cls=0x201, bits={"0": 1}),
    dict(BASE, cls=0x203, bits={"0": 1}),
    dict(BASE, cls=0x203, bits={"0": 1, "8": 1}),
    dict(BASE, cls=0x208, bits={"0": 1}),
    dict(BASE, cls=0x208, bits={"0": 1, "5": 1}),
    dict(BASE, cls=0x208, bits={"0": 1, "0xa": 1}),
    dict(BASE, cls=0x209, bits={"0": 1}),
    dict(BASE, cls=0x202, bits={"0": 1}),
    dict(BASE, cls=0x204, bits={"0": 1}),
    dict(BASE, cls=0x219),
    dict(BASE, cls=0x21B),
    dict(BASE, cls=0x21A, found=0),
    dict(BASE, cls=0x219, b48=0),
    dict(BASE, cls=0x219, d44=1),
    dict(BASE, cls=0x219, state=2),
    dict(BASE, cls=0x219, own90=1),
    dict(BASE, cls=0x100, bits={"0": 1}),
]


def make_case(rng):
    return {
        "cls": rng.choice([0x1FF, 0x200, 0x201, 0x202, 0x203, 0x204, 0x208, 0x209, 0x219, 0x21A, 0x21B, 0x100]),
        "state": rng.choice([0, 1, 2]),
        "own90": rng.choice([0, 0, 1]),
        "found": rng.choice([0, 1, 1]),
        "b48": rng.choice([0, 1, 1]),
        "d44": rng.choice([0, 0, 1]),
        "bits": {str(k): rng.choice([0, 0, 1]) for k in (0, 1, 4, 5, 6, 7, 8, 9, 10)},
        "arg2": rng.randrange(1 << 32),
    }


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
