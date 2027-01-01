# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00493e10 (hire_icon_type1_draw) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python hire_icon_type1_draw.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_00493e10

FUN_00493e10 (0x00493e10..0x00493ea0, 145 bytes) draws a hireling icon, EBX and ESI inputs and
three stack words (ret 0xc): a value, a pointer to the x position and a
pointer to a spacing. It clears a 0x48-byte stack buffer (memset
FUN_00681ef0) and answers 0 when FUN_00493240(ECX arg0, EDX EBX, &arg0, 0)
is 0. Otherwise it calls FUN_00493a00(ECX arg0, EDX arg1 pointer, EBX),
FUN_00493020(EAX EBX, [arg1], [ESI]). When *arg2 is non-zero, *ESI -=
*arg2 and *arg2 = 0; otherwise *arg2 = 0xa and *ESI += 0xa. It draws with
FUN_004f6480(buffer, [arg1], 0x3c, -1, 1, 0), adds 0x38 to *arg1 and
answers 1. The callees are stubbed and recorded.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_EBP, UC_X86_REG_ECX, UC_X86_REG_EDX

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
LIMIT = 4000
SEED = 731
NAME = "hire_icon_type1_draw"

FUNC = 0x00493E10
PREPARE = 0x00493240
MEASURE = 0x00493A00
PLACE = 0x00493020
DRAW = 0x004F6480


def frame_pointer(engine, value):
    offset = value - engine.mu.reg_read(UC_X86_REG_EBP)
    labels = {
        -0x48: "frame-0x48",
        0x8: "frame+0x8",
    }
    return labels.get(offset, value)


class Rig:
    def __init__(self, machine):
        self.machine = machine
        self.case = None
        self.calls = []
        self.xpos = machine.alloc(4)
        self.spacing = machine.alloc(4)
        self.esi = machine.alloc(4)
        machine.hook(PREPARE, self._prepare, 2)
        machine.hook(MEASURE, self._measure, 1)
        machine.hook(PLACE, self._place, 2)
        machine.hook(DRAW, self._draw, 6)

    def reset(self, case):
        self.case = case
        self.calls = []

    def _prepare(self, e):
        self.calls.append(("prepare", e.mu.reg_read(UC_X86_REG_ECX), e.mu.reg_read(UC_X86_REG_EDX),
                           e.r32(e.arg(0)), e.arg(1), frame_pointer(e, e.arg(0))))
        if self.case["prep_sets"] is not None:
            e.w32(e.arg(0), self.case["prep_sets"])
        return self.case["prep"]

    def _measure(self, e):
        self.calls.append(("measure", e.mu.reg_read(UC_X86_REG_ECX), e.mu.reg_read(UC_X86_REG_EDX) == self.xpos,
                           e.arg(0)))
        return 0

    def _place(self, e):
        self.calls.append(("place", e.mu.reg_read(UC_X86_REG_EAX), e.arg(0), e.arg(1)))
        return 0

    def _draw(self, e):
        buf = e.read(e.arg(0), 0x34) + e.read(e.arg(0) + 0x38, 0x10)
        self.calls.append(("draw", (frame_pointer(e, e.arg(0)), bytes(buf),
                                    e.r32(e.arg(0) + 0x34)), e.arg(1), e.arg(2), e.arg(3), e.arg(4), e.arg(5)))
        return 0


RIG = None


def setup(machine):
    global RIG
    RIG = Rig(machine)


def run_case(machine, case):
    rig = RIG
    rig.reset(case)
    m = machine
    m.w32(rig.xpos, case["x"])
    m.w32(rig.spacing, case["spacing"])
    m.w32(rig.esi, case["s"])
    answer = m.call(FUNC, case["arg0"], rig.xpos, rig.spacing, limit=LIMIT, require_return=True,
                    regs={"ebx": case["ebx"], "esi": rig.esi})
    return answer, m.r32(rig.xpos), m.r32(rig.spacing), m.r32(rig.esi), list(rig.calls)


def model(case, step=0x38, bump=0xA):
    calls = []
    x, spacing, s = case["x"], case["spacing"], case["s"]
    calls.append(("prepare", case["arg0"], case["ebx"], case["arg0"], 0, "frame+0x8"))
    if case["prep"] == 0:
        return 0, x, spacing, s, calls
    arg0 = case["arg0"] if case["prep_sets"] is None else case["prep_sets"]
    calls.append(("measure", arg0, True, case["ebx"]))
    calls.append(("place", case["ebx"], x, s))
    if spacing != 0:
        s = (s - spacing) & 0xFFFFFFFF
        spacing = 0
    else:
        spacing = bump
        s = (s + bump) & 0xFFFFFFFF
    calls.append(("draw", ("frame-0x48", bytes(0x44), case["prep"] & 0xFFFFFFFF),
                      x, 0x3C, 0xFFFFFFFF, 1, 0))
    x = (x + step) & 0xFFFFFFFF
    return 1, x, spacing, s, calls


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "advance_0x30":
        return model(case, step=0x30)
    if name == "bump_0xb":
        return model(case, bump=0xB)
    if name == "spacing_branch_swapped":
        alt = dict(case, spacing=0 if case["spacing"] else 1)
        answer, x, spacing, s, calls = model(alt)
        return answer, x, case["spacing"] if spacing == 0 and case["spacing"] else spacing, s, calls
    if name == "prep_failure_ignored":
        return model(dict(case, prep=1))
    raise ValueError(name)


MUTATIONS = {
    "advance_0x30": "x advanced by 0x30 instead of 0x38",
    "bump_0xb": "spacing 0xb used instead of 0xa",
    "spacing_branch_swapped": "spacing branches swapped",
    "prep_failure_ignored": "FUN_00493240 result 0 not returned",
}

BASE = {"arg0": 0x1234, "ebx": 7, "x": 100, "spacing": 0, "s": 50, "prep": 1, "prep_sets": None}

FIXED_CASES = [
    dict(BASE),
    dict(BASE, spacing=5),
    dict(BASE, prep=0),
    dict(BASE, prep_sets=0x9999),
    dict(BASE, spacing=0xFFFFFFFF, s=3),
    dict(BASE, x=0xFFFFFFF0, spacing=2),
]


def make_case(rng):
    return {"arg0": rng.randrange(1 << 32), "ebx": rng.randrange(1 << 32), "x": rng.randrange(1 << 32),
            "spacing": rng.choice([0, 0, 1, 5, 0xFFFFFFFF]), "s": rng.randrange(1 << 32),
            "prep": rng.choice([0, 1, 1, 1]), "prep_sets": rng.choice([None, None, 0x9999])}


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
