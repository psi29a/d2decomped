# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0059e970 (cube_part_pickup) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python cube_part_pickup.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_0059e970

FUN_0059e970 (0x0059e970..0x0059ea1b, 172 bytes) counts picked-up quest
items, fastcall ECX quest record, EDX event. With data = record +0x18, it
asks FUN_00558110(event +0, EDX event +0xc, code) for the codes 'msf ',
'vip ', 'box ' and 'hst ', and adds 1 to data +0x18, +0x24, +0x20 and
+0x1c for each non-zero answer. When data byte +0x2b is set and either
data +0x1c is positive (signed) or data +0x20, +0x24 and +0x18 are all
non-zero, it looks up quest record 0xd (FUN_00543640(game record +4, EDX
0xd)). When that record exists, its byte +9 is set and its data byte +0xe
is not 1, its data byte +0x10 is cleared. The callees are stubbed and
recorded with pointer labels.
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
SEED = 786
NAME = "cube_part_pickup"

FUNC = 0x0059E970
ITEM_CODE = 0x00558110
QUEST_RECORD = 0x00543640
CODES = {0x2066736D: "msf", 0x20706976: "vip", 0x20786F62: "box", 0x20747368: "hst"}


class Rig:
    def __init__(self, machine):
        self.machine = machine
        self.record = machine.alloc(0x100)
        self.game = machine.alloc(0x40)
        self.data = machine.alloc(0x40)
        self.event = machine.alloc(0x20)
        self.owner = machine.alloc(0x10)
        self.other = machine.alloc(0x100)
        self.other_data = machine.alloc(0x40)
        self.calls = []
        machine.w32(self.record + 4, self.game)
        machine.w32(self.record + 0x18, self.data)
        machine.w32(self.event, self.owner)
        machine.w32(self.other + 0x18, self.other_data)
        machine.hook(ITEM_CODE, self._code, 1)
        machine.hook(QUEST_RECORD, self._record, 0)

    def reset(self, case):
        self.case = case
        self.calls = []

    def label(self, ptr):
        if ptr == 0:
            return "null"
        for name, addr in (("owner", self.owner), ("event_id", self.event + 0xC), ("game", self.game),
                           ("record", self.record), ("event", self.event)):
            if ptr == addr:
                return name
        return "other"

    def _code(self, e):
        code = e.arg(0)
        self.calls.append(("code", self.label(e.mu.reg_read(UC_X86_REG_ECX)),
                           e.mu.reg_read(UC_X86_REG_EDX), CODES.get(code, hex(code))))
        return 1 if CODES.get(code) in self.case["match"] else 0

    def _record(self, e):
        self.calls.append(("record", self.label(e.mu.reg_read(UC_X86_REG_ECX)), e.mu.reg_read(UC_X86_REG_EDX)))
        return self.other if self.case["other"] else 0


RIG = None


def setup(machine):
    global RIG
    RIG = Rig(machine)

FIELDS = (0x18, 0x1C, 0x20, 0x24)


def run_case(machine, case):
    rig = RIG
    rig.reset(case)
    snap = dict(case)
    m = machine
    for off in FIELDS:
        m.w32(rig.data + off, snap["counts"][str(off)] & 0xFFFFFFFF)
    m.mu.mem_write(rig.data + 0x2B, bytes([snap["armed"]]))
    m.mu.mem_write(rig.other + 9, bytes([snap["open"]]))
    m.mu.mem_write(rig.other_data + 0xE, bytes([snap["e"]]))
    m.mu.mem_write(rig.other_data + 0x10, b"\xee")
    m.w32(rig.event + 0xC, 0x5151)
    m.call(FUNC, ecx=rig.record, edx=rig.event, limit=LIMIT, require_return=True)
    counts = [m.r32(rig.data + off) for off in FIELDS]
    return counts, m.read(rig.other_data + 0x10, 1)[0], list(rig.calls)


def signed(v):
    v &= 0xFFFFFFFF
    return v - (1 << 32) if v >= 1 << 31 else v


def model(case, positive=True, record_id=0xD):
    calls = []
    c = {off: case["counts"][str(off)] & 0xFFFFFFFF for off in FIELDS}
    out10 = 0xEE
    for code, off in (("msf", 0x18), ("vip", 0x24), ("box", 0x20), ("hst", 0x1C)):
        calls.append(("code", "owner", 0x5151, code))
        if code in case["match"]:
            c[off] = (c[off] + 1) & 0xFFFFFFFF
    if case["armed"] != 0:
        ready = (signed(c[0x1C]) > 0) if positive else (c[0x1C] != 0)
        if not ready and c[0x1C] == 0 and c[0x20] != 0 and c[0x24] != 0 and c[0x18] != 0:
            ready = True
        if ready:
            calls.append(("record", "game", record_id))
            if case["other"] and case["open"] != 0 and case["e"] != 1:
                out10 = 0
    return [c[off] for off in FIELDS], out10, calls


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "count_nonnegative":
        return model(case, positive=False)
    if name == "record_0xc":
        return model(case, record_id=0xC)
    if name == "armed_ignored":
        return model(dict(case, armed=1))
    if name == "e_ignored":
        return model(dict(case, e=0))
    raise ValueError(name)


MUTATIONS = {
    "count_nonnegative": "data +0x1c tested != 0 instead of > 0",
    "record_0xc": "quest record 0xc looked up instead of 0xd",
    "armed_ignored": "data byte +0x2b ignored",
    "e_ignored": "other data byte +0xe ignored",
}

BASE = {"counts": {"24": 0, "28": 0, "32": 0, "36": 0}, "armed": 1, "other": True, "open": 1, "e": 0, "match": []}

FIXED_CASES = [
    dict(BASE),
    dict(BASE, match=["msf"]),
    dict(BASE, match=["hst"]),
    dict(BASE, match=["box", "vip", "msf"]),
    dict(BASE, match=[], counts={"24": 0, "28": 0xFFFFFFFF, "32": 0, "36": 0}),
    dict(BASE, armed=0, match=["hst"]),
    dict(BASE, other=False, match=["hst"]),
    dict(BASE, open=0, match=["hst"]),
    dict(BASE, e=1, match=["hst"]),
    dict(BASE, counts={"24": 1, "28": 0, "32": 1, "36": 1}),
    dict(BASE, counts={"24": 1, "28": 0, "32": 0, "36": 1}),
]


def make_case(rng):
    vals = [0, 1, 2, 0xFFFFFFFF]
    return {"counts": {str(off): rng.choice(vals) for off in FIELDS}, "armed": rng.choice([0, 1, 1]),
            "other": rng.random() < 0.85, "open": rng.choice([0, 1, 1]), "e": rng.choice([0, 1]),
            "match": [c for c in ("msf", "vip", "box", "hst") if rng.random() < 0.5]}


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
