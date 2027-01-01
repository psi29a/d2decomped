# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0045ad60 (top_right_panel_lines) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python top_right_panel_lines.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_0045ad60

FUN_0045ad60 (0x0045ad60..0x0045aded, 142 bytes) draws the top-right panel
lines, no argument. It returns when [0x7a0634] is 0, when FUN_00463de0() is 0 (called twice; the second result is the unit), or when that unit.s
room FUN_00620bb0 is null. Otherwise it calls FUN_00457520, FUN_00459700
and FUN_0045ac90, sets 0x7a51bc to 0x18, takes ESI = FUN_0044db30(), sets
font 1 with FUN_00502ef0 and keeps the previous font in EDI, then calls
FUN_00459e90, FUN_0045a050, FUN_0045a0a0 and FUN_0045a190. When ESI is 6
or 8 it calls FUN_0045a120. It calls FUN_0044dcc0 and, when that is
non-zero, FUN_00459ff0. It ends by restoring the previous font with a tail
jump to FUN_00502ef0(ECX EDI). The callees are stubbed and recorded.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
LIMIT = 4000
SEED = 726
NAME = "top_right_panel_lines"

FUNC = 0x0045AD60
LEVEL = 0x007A0634
LINE_HEIGHT = 0x007A51BC

CALLEES = {
    0x00463DE0: "unit",
    0x00620BB0: "room",
    0x00457520: "a",
    0x00459700: "b",
    0x0045AC90: "c",
    0x0044DB30: "kind",
    0x00502EF0: "font",
    0x00459E90: "d",
    0x0045A050: "e",
    0x0045A0A0: "f",
    0x0045A190: "g",
    0x0045A120: "h",
    0x0044DCC0: "extra",
    0x00459FF0: "i",
}


class Rig:
    def __init__(self, machine):
        self.machine = machine
        self.case = None
        self.calls = []
        self.unit = machine.alloc(0x20)
        self.room = machine.alloc(0x20)
        self.unit_calls = 0
        for addr, label in CALLEES.items():
            machine.hook(addr, self._make(label), 1 if label == "room" else 0)

    def reset(self, case):
        self.case = case
        self.calls = []
        self.unit_calls = 0

    def _make(self, label):
        def hook(e):
            if label == "unit":
                self.unit_calls += 1
                self.calls.append(("unit", self.unit_calls))
                if self.unit_calls == 1:
                    return 1 if self.case["first"] else 0
                return self.unit if self.case["unit"] else 0
            if label == "room":
                self.calls.append(("room", e.arg(0) == (self.unit if self.case["unit"] else 0)))
                return self.room if self.case["room"] else 0
            if label == "kind":
                self.calls.append(("kind",))
                return self.case["kind"]
            if label == "font":
                self.calls.append(("font", e.mu.reg_read(UC_X86_REG_ECX)))
                return self.case["prev"]
            if label == "extra":
                self.calls.append(("extra",))
                return self.case["extra"]
            self.calls.append((label, self.machine.r32(LINE_HEIGHT)))
            return 0
        return hook


RIG = None


def setup(machine):
    global RIG
    RIG = Rig(machine)


def run_case(machine, case):
    rig = RIG
    rig.reset(case)
    machine.w32(LEVEL, case["level"])
    machine.w32(LINE_HEIGHT, 0xEEEEEEEE)
    machine.call(FUNC, limit=LIMIT, require_return=True)
    return machine.r32(LINE_HEIGHT), list(rig.calls)


def model(case, kinds=(6, 8), height=0x18):
    calls = []
    if case["level"] == 0:
        return 0xEEEEEEEE, calls
    calls.append(("unit", 1))
    if not case["first"]:
        return 0xEEEEEEEE, calls
    calls.append(("unit", 2))
    calls.append(("room", True))
    if not case["room"]:
        return 0xEEEEEEEE, calls
    calls += [("a", 0xEEEEEEEE), ("b", 0xEEEEEEEE), ("c", 0xEEEEEEEE), ("kind",), ("font", 1)]
    calls += [(label, height) for label in ("d", "e", "f", "g")]
    if case["kind"] in kinds:
        calls.append(("h", height))
    calls.append(("extra",))
    if case["extra"]:
        calls.append(("i", height))
    calls.append(("font", case["prev"]))
    return height, calls


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "kind_7_too":
        return model(case, kinds=(6, 7, 8))
    if name == "height_0x10":
        return model(case, height=0x10)
    if name == "extra_ignored":
        return model(dict(case, extra=0))
    if name == "font_not_restored":
        line, calls = model(case)
        if calls and calls[-1][0] == "font" and len(calls) > 2:
            calls = calls[:-1]
        return line, calls
    raise ValueError(name)


MUTATIONS = {
    "kind_7_too": "FUN_0045a120 also called for kind 7",
    "height_0x10": "0x7a51bc set to 0x10 instead of 0x18",
    "extra_ignored": "FUN_0044dcc0 result ignored",
    "font_not_restored": "previous font not restored",
}

BASE = {"level": 1, "first": True, "unit": True, "room": True, "kind": 6, "prev": 3, "extra": 1}

FIXED_CASES = [
    dict(BASE),
    dict(BASE, level=0),
    dict(BASE, first=False),
    dict(BASE, unit=False),
    dict(BASE, room=False),
    dict(BASE, kind=8),
    dict(BASE, kind=7),
    dict(BASE, kind=0, extra=0),
    dict(BASE, prev=0, extra=0),
]


def make_case(rng):
    return {"level": rng.choice([0, 1, 1, 1]), "first": rng.random() < 0.85, "unit": rng.random() < 0.85,
            "room": rng.random() < 0.85, "kind": rng.choice([0, 6, 7, 8, 9]), "prev": rng.randrange(6),
            "extra": rng.choice([0, 1])}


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
