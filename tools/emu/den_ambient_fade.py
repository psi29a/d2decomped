# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0046bd50 (den_ambient_fade) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python den_ambient_fade.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_0046bd50

FUN_0046bd50 (0x0046bd50..0x0046bdc0, 113 bytes) gives the Den of Evil
ambient fade. Stdcall with three byte pointers (ret 0xc). It answers 0
when DAT_007a745c is nonzero or FUN_004b92e0(0, 1) is 0. Otherwise it
writes 0xff, 0x40 and 0x30 through the three pointers. When the counter
DAT_007129cc is -1 it answers 0x50. Otherwise it answers the integer part
of fog_cos(counter * 128 / 30) * 80.0, computed by FUN_0040b330 and the
CRT conversion FUN_00682fd0, which run as game.exe's own code.
"""
import argparse
import hashlib
import math
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
LIMIT = 8000
SEED = 673
NAME = "den_ambient_fade"

FUNC = 0x0046BD50
PANEL = 0x004B92E0
GATE = 0x007A745C
COUNTER = 0x007129CC
COS_TABLE = 0x00707800

RIG = None


class Rig:
    def __init__(self, machine):
        self.case = None
        self.calls = []
        machine.hook(PANEL, self._panel, 2)

    def _panel(self, e):
        self.calls.append(("panel", e.arg(0), e.arg(1)))
        return self.case["panel"]


def setup(machine):
    global RIG
    RIG = Rig(machine)


def s32(v):
    v &= 0xFFFFFFFF
    return v - (1 << 32) if v & 0x80000000 else v


def run_case(machine, case):
    rig = RIG
    rig.case = case
    rig.calls = []
    machine.w32(GATE, case["gate"])
    machine.w32(COUNTER, case["counter"] & 0xFFFFFFFF)
    outs = [machine.alloc(4) for _ in range(3)]
    for o in outs:
        machine.w32(o, 0x55555555)
    ret = machine.call(FUNC, *outs, limit=LIMIT, require_return=True)
    return ret & 0xFFFFFFFF, [machine.read(o, 1)[0] for o in outs], rig.calls


def scaled(counter, mul=128, div=30):
    v = s32((s32(counter) * mul) & 0xFFFFFFFF)
    return int(v / div)


def model(machine_table, case, mul=128, div=30, scale=80.0, none_value=0x50):
    if case["gate"] != 0:
        return 0, [0x55, 0x55, 0x55], []
    calls = [("panel", 0, 1)]
    if case["panel"] == 0:
        return 0, [0x55, 0x55, 0x55], calls
    outs = [0xFF, 0x40, 0x30]
    if s32(case["counter"]) == -1:
        return none_value, outs, calls
    idx = scaled(case["counter"], mul, div)
    c = machine_table[(idx + 0x80) & 0x1FF]
    value = math.trunc(c * scale)
    return value & 0xFFFFFFFF, outs, calls


TABLE = None


def f32(b):
    u = int.from_bytes(b, "little")
    sign = -1.0 if u >> 31 else 1.0
    exp = (u >> 23) & 0xFF
    frac = u & 0x7FFFFF
    if exp == 0:
        return sign * math.ldexp(frac, -149)
    if exp == 0xFF:
        return sign * math.inf if frac == 0 else math.nan
    return sign * math.ldexp(frac | 0x800000, exp - 150)


def table(machine):
    global TABLE
    if TABLE is None:
        raw = machine.read(COS_TABLE, 4 * 512)
        TABLE = [f32(raw[4 * i:4 * i + 4]) for i in range(512)]
    return TABLE


MACHINE = None


def predict(case):
    return model(table(MACHINE), case)


def mutated_predict(name, case):
    t = table(MACHINE)
    if name == "mul_127":
        return model(t, case, mul=127)
    if name == "div_29":
        return model(t, case, div=29)
    if name == "scale_79":
        return model(t, case, scale=79.0)
    if name == "none_0x4f":
        return model(t, case, none_value=0x4F)
    raise ValueError(name)


MUTATIONS = {
    "mul_127": "counter scaled by 127/30",
    "div_29": "counter scaled by 128/29",
    "scale_79": "cosine scaled by 79",
    "none_0x4f": "counter -1 answers 0x4f",
}

FIXED_CASES = [
    {"gate": 0, "panel": 1, "counter": 0},
    {"gate": 1, "panel": 1, "counter": 0},
    {"gate": 0, "panel": 0, "counter": 0},
    {"gate": 0, "panel": 1, "counter": -1},
    {"gate": 0, "panel": 1, "counter": 1},
    {"gate": 0, "panel": 1, "counter": 15},
    {"gate": 0, "panel": 1, "counter": 29},
    {"gate": 0, "panel": 1, "counter": 30},
    {"gate": 0, "panel": 1, "counter": -7},
    {"gate": 0, "panel": 1, "counter": 45},
]


def make_case(rng):
    return {"gate": rng.choice([0, 0, 0, 1]), "panel": rng.choice([0, 1, 1, 1]),
            "counter": rng.choice([-1, 0, 1, 5, 15, 29, 30, 31, -7, rng.randrange(-60, 90)])}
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

    global MACHINE
    machine = emu.Emu(args.exe)
    MACHINE = machine
    setup(machine)
    table(machine)  # Snapshot the original table before any case runs.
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
