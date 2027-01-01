# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_005b8e10 (a3q4_item_alert) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python a3q4_item_alert.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_005b8e10

FUN_005b8e10 (0x005b8e10..0x005b8eb1, 162 bytes) is an act 3 quest 4 item
alert check, fastcall ECX quest record, EDX item class, three stack words
(ret 0xc): the event and, second, the quest bits. It answers 0 when quest
0x13 bit 0 is set. For class 0xfd it answers 0 when FUN_00558110(game
record +4, EDX event, 0x20333367) is non-zero, else 1 when record state
+0xc is 1 and 0 otherwise. For class 0xff it answers 1 when that call is
non-zero, otherwise 1 only when quest 0x13 bit 6 is set and bit 8 is
clear. For class 0xfc it answers 1 only when bit 6 is set and bit 7 is
clear. Other classes answer 0. The callees are stubbed and recorded with
pointer labels.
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
SEED = 767
NAME = "a3q4_item_alert"

FUNC = 0x005B8E10
QUEST_BIT = 0x0065C310
ITEM_CODE = 0x00558110


class Rig:
    def __init__(self, machine):
        self.machine = machine
        self.record = machine.alloc(0x100)
        self.game = machine.alloc(0x40)
        self.event = machine.alloc(0x20)
        self.bits = machine.alloc(0x40)
        self.calls = []
        machine.w32(self.record + 4, self.game)
        machine.hook(QUEST_BIT, self._bit, 3)
        machine.hook(ITEM_CODE, self._code, 1)

    def reset(self, case):
        self.case = case
        self.calls = []

    def label(self, ptr):
        if ptr == 0:
            return "null"
        if ptr == self.bits:
            return "bits"
        if ptr == self.event:
            return "event"
        if ptr == self.game:
            return "game"
        return "other"

    def _bit(self, e):
        self.calls.append(("bit", self.label(e.arg(0)), e.arg(1), e.arg(2)))
        return self.case["bits"].get(str(e.arg(2)), 0) if e.arg(1) == 0x13 else 0

    def _code(self, e):
        self.calls.append(("code", self.label(e.mu.reg_read(UC_X86_REG_ECX)),
                           self.label(e.mu.reg_read(UC_X86_REG_EDX)), e.arg(0)))
        return self.case["code"]


RIG = None


def setup(machine):
    global RIG
    RIG = Rig(machine)


def run_case(machine, case):
    rig = RIG
    rig.reset(case)
    snap = dict(case)
    machine.mu.mem_write(rig.record + 0xC, bytes([snap["state"]]))
    answer = machine.call(FUNC, rig.event, rig.bits, snap["arg2"], ecx=rig.record, edx=snap["cls"],
                          limit=LIMIT, require_return=True)
    return answer & 0xFF, list(rig.calls)


def model(case, cls_fd=0xFD, bit_b=8):
    calls = []

    def ask(index):
        calls.append(("bit", "bits", 0x13, index))
        return case["bits"].get(str(index), 0) != 0

    def code():
        calls.append(("code", "game", "event", 0x20333367))
        return case["code"] != 0

    if ask(0):
        return 0, calls
    cls = case["cls"]
    if cls == cls_fd:
        if code():
            return 0, calls
        return (1 if case["state"] == 1 else 0), calls
    if cls == 0xFF:
        if code():
            return 1, calls
        if not ask(6):
            return 0, calls
        return (0 if ask(bit_b) else 1), calls
    if cls == 0xFC:
        if not ask(6):
            return 0, calls
        return (0 if ask(7) else 1), calls
    return 0, calls


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "class_0xfe":
        return model(case, cls_fd=0xFE)
    if name == "bit_9_for_ff":
        return model(case, bit_b=9)
    if name == "state_ignored":
        return model(dict(case, state=1))
    if name == "code_ignored":
        return model(dict(case, code=0))
    raise ValueError(name)


MUTATIONS = {
    "class_0xfe": "class 0xfe taken as class 0xfd",
    "bit_9_for_ff": "bit 9 tested instead of bit 8 for class 0xff",
    "state_ignored": "record state +0xc ignored for class 0xfd",
    "code_ignored": "FUN_00558110 result ignored",
}

BASE = {"cls": 0xFD, "state": 1, "code": 0, "bits": {}, "arg2": 0x2222}

FIXED_CASES = [
    dict(BASE),
    dict(BASE, state=2),
    dict(BASE, code=1),
    dict(BASE, bits={"0": 1}),
    dict(BASE, cls=0xFF, code=1),
    dict(BASE, cls=0xFF, bits={"6": 1}),
    dict(BASE, cls=0xFF, bits={"6": 1, "8": 1}),
    dict(BASE, cls=0xFF),
    dict(BASE, cls=0xFC, bits={"6": 1}),
    dict(BASE, cls=0xFC, bits={"6": 1, "7": 1}),
    dict(BASE, cls=0xFC),
    dict(BASE, cls=0xFE),
]


def make_case(rng):
    return {"cls": rng.choice([0xFD, 0xFF, 0xFC, 0xFE]), "state": rng.choice([0, 1, 2]),
            "code": rng.choice([0, 0, 1]), "bits": {str(k): rng.choice([0, 0, 1]) for k in (0, 6, 7, 8, 9)},
            "arg2": rng.randrange(1 << 32)}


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
