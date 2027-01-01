# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0056caf0 (object_skill_effect) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python object_skill_effect.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_0056caf0

FUN_0056caf0 (0x0056caf0..0x0056cb93, 163 bytes) applies a skill effect
to an object. ECX and EDX are the two objects, and two stack words
(ret 8) are the skill id and a second argument. It calls
FUN_00553540(ECX, EDX). When that returns 0 it returns 0. Otherwise it
finds the skill row at txt +0xb98 plus id times 0x23c when the id is not
negative and below the count at txt +0xba0, where txt is the pointer at
0x744304. An id outside that range leaves a null row, which the
following read does not guard, so the cases keep the skill id in range. It clears a 0x70-byte stack
buffer, stores dword 2 at the start and word 9 at +4, and stores at +8
the skill row dword +0x1a8 shifted left by byte +0x1a4. It stores 1 at
buffer +0x60, calls FUN_0057dbf0 with ECX and EDX unchanged, and stack
arguments the FUN_00553540 result, the buffer and 0x80, then returns 1.
The two callees and memset are stubbed and recorded.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
LIMIT = 4000
SEED = 769
NAME = "object_skill_effect"

FUNC = 0x0056CAF0
LOOKUP = 0x00553540
MEMSET = 0x00681EF0
APPLY = 0x0057DBF0
TXT_PTR = 0x00744304
ROWS = 3
STRIDE = 0x23C


class Rig:
    def __init__(self, machine):
        self.machine = machine
        self.left = machine.alloc(0x20)
        self.right = machine.alloc(0x20)
        self.found = machine.alloc(0x20)
        self.txt = machine.alloc(0xC00)
        self.rows = machine.alloc(STRIDE * ROWS)
        self.calls = []
        self.buf = None
        machine.w32(TXT_PTR, self.txt)
        machine.hook(LOOKUP, self._lookup, 2)
        machine.hook(MEMSET, self._memset, 0)
        machine.hook(APPLY, self._apply, 3)

    def reset(self, case):
        self.case = case
        self.calls = []
        self.buf = None

    def label(self, ptr):
        if ptr == 0:
            return "null"
        if ptr == self.left:
            return "left"
        if ptr == self.right:
            return "right"
        if ptr == self.found:
            return "found"
        if self.buf is not None and ptr == self.buf:
            return "buffer"
        return "other"

    def _lookup(self, e):
        self.calls.append(("lookup", self.label(e.arg(0)), self.label(e.arg(1))))
        return self.found if self.case["found"] else 0

    def _memset(self, e):
        self.buf = e.arg(0)
        self.calls.append(("memset", "buffer", e.arg(1), e.arg(2)))
        self.machine.mu.mem_write(e.arg(0), bytes([e.arg(1) & 0xFF]) * e.arg(2))
        return e.arg(0)

    def _apply(self, e):
        from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX
        raw = bytes(self.machine.mu.mem_read(e.arg(1), 0x70))
        words = [int.from_bytes(raw[i:i + 4], "little") for i in range(0, 0x70, 4)]
        self.calls.append(("apply", self.label(e.mu.reg_read(UC_X86_REG_ECX)),
                           self.label(e.mu.reg_read(UC_X86_REG_EDX)),
                           self.label(e.arg(0)), self.label(e.arg(1)), e.arg(2), words))
        return 0


RIG = None


def setup(machine):
    global RIG
    RIG = Rig(machine)


def run_case(machine, case):
    rig = RIG
    rig.reset(case)
    snap = dict(case)
    machine.w32(rig.txt + 0xBA0, snap["skill_count"])
    machine.w32(rig.txt + 0xB98, rig.rows)
    for i, row in enumerate(snap["rows"]):
        machine.mu.mem_write(rig.rows + i * STRIDE + 0x1A4, bytes([row["shift"]]))
        machine.w32(rig.rows + i * STRIDE + 0x1A8, row["value"])
    answer = machine.call(FUNC, snap["skill"] & 0xFFFFFFFF, snap["arg2"],
                          ecx=rig.left, edx=rig.right, limit=LIMIT, require_return=True)
    return answer & 0xFFFFFFFF, list(rig.calls)


def signed32(v):
    v &= 0xFFFFFFFF
    return v - (1 << 32) if v >= 1 << 31 else v


def model(case, marker=9, shift_mask=31):
    calls = [("lookup", "left", "right")]
    if not case["found"]:
        return 0, calls
    skill = signed32(case["skill"])
    if 0 <= skill < case["skill_count"]:
        row = case["rows"][skill]
        shifted = (row["value"] << (row["shift"] & shift_mask)) & 0xFFFFFFFF
    else:
        shifted = None
    calls.append(("memset", "buffer", 0, 0x70))
    words = [0] * (0x70 // 4)
    words[0] = 2
    words[1] = marker
    if shifted is not None:
        words[2] = shifted
    words[0x60 // 4] = 1
    calls.append(("apply", "left", "right", "found", "buffer", 0x80, words))
    return 1, calls


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "marker_8":
        return model(case, marker=8)
    if name == "lookup_ignored":
        return model(dict(case, found=1))
    if name == "shift_ignored":
        alt = dict(case)
        alt["rows"] = [dict(r, shift=0) for r in case["rows"]]
        return model(alt)
    if name == "always_zero":
        return 0, []
    raise ValueError(name)


MUTATIONS = {
    "marker_8": "word at buffer +4 stored as 8 instead of 9",
    "lookup_ignored": "FUN_00553540 result of 0 still continues",
    "shift_ignored": "skill row value not shifted",
    "always_zero": "always returns 0",
}

ROWS_BASE = [{"shift": 1, "value": 3}, {"shift": 2, "value": 5}, {"shift": 0, "value": 7}]
BASE = {"found": 1, "skill": 1, "arg2": 0, "skill_count": 3, "rows": ROWS_BASE}

FIXED_CASES = [
    dict(BASE),
    dict(BASE, found=0),
    dict(BASE, skill=0),
    dict(BASE, skill=2),
]


def make_case(rng):
    return {"found": rng.choice([0, 1, 1]), "skill": rng.choice([0, 1, 2]),
            "arg2": rng.randrange(8), "skill_count": 3,
            "rows": [{"shift": rng.randrange(0, 4), "value": rng.randrange(1, 20)} for _ in range(ROWS)]}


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
