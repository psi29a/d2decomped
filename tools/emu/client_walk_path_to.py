# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_004804a0 (client_walk_path_to) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python client_walk_path_to.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_004804a0

FUN_004804a0 (0x004804a0..0x004804cc, 47 bytes) is fastcall with the unit in
ECX, x in EDX and y on the stack (ret 4). It takes the path at unit +0x2c and
calls FUN_00648ad0(path, x, y). It then calls FUN_00649970(path, unit,
bit 0x15 of the dword at unit +0xc4) and returns that call's EAX.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
LIMIT = 2000


FUNC = 0x004804A0
PATH_TARGET = 0x00648AD0
PATH_CALC = 0x00649970
PATH_OFF = 0x2C
FLAGS_OFF = 0xC4
BIT = 0x15


class Rig:
    def __init__(self, machine, ret_val):
        self.reset(ret_val)
        machine.hook(PATH_TARGET, self._on_target, 3)
        machine.hook(PATH_CALC, self._on_calc, 3)

    def reset(self, ret_val):
        self.calls = []
        self.ret_val = ret_val

    def _on_target(self, e):
        self.calls.append(("target", e.arg(0), e.arg(1), e.arg(2)))
        return 0

    def _on_calc(self, e):
        self.calls.append(("calc", e.arg(0), e.arg(1), e.arg(2)))
        return self.ret_val


def run_case(machine, case):
    unit = machine.alloc(0x100)
    path = machine.alloc(0x80)
    machine.w32(unit + PATH_OFF, path)
    machine.w32(unit + FLAGS_OFF, case["flags"])
    rig = getattr(machine, "_oracle_rig", None)
    if rig is None:
        rig = Rig(machine, case["ret_val"])
        machine._oracle_rig = rig
    else:
        rig.reset(case["ret_val"])
    eax = machine.call(FUNC, case["y"], ecx=unit, edx=case["x"], limit=LIMIT, require_return=True)
    calls = []
    for kind, a, b, c in rig.calls:
        a = "path" if a == path else a
        if kind == "calc":
            b = "unit" if b == unit else b
        calls.append((kind, a, b, c))
    return eax, calls


def model(case, bit=BIT, swap_xy=False, pass_bit=True):
    x, y = (case["y"], case["x"]) if swap_xy else (case["x"], case["y"])
    flag = (case["flags"] >> bit) & 1 if pass_bit else 0
    return case["ret_val"], [("target", "path", x, y), ("calc", "path", "unit", flag)]


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "swap_xy":
        return model(case, swap_xy=True)
    if name == "bit_14":
        return model(case, bit=0x14)
    if name == "bit_16":
        return model(case, bit=0x16)
    if name == "bit_always_zero":
        return model(case, pass_bit=False)
    if name == "wrong_return":
        ret, calls = model(case)
        return ret ^ 0xFFFFFFFF, calls
    raise ValueError(name)


MUTATIONS = {
    "swap_xy": "x and y swapped for FUN_00648ad0",
    "bit_14": "bit 0x14 of unit +0xc4 used instead of bit 0x15",
    "bit_16": "bit 0x16 of unit +0xc4 used instead of bit 0x15",
    "bit_always_zero": "unit +0xc4 bit 0x15 not passed",
    "wrong_return": "FUN_00649970 result not returned",
}

FIXED_CASES = [
    {"x": 10, "y": 20, "flags": 0, "ret_val": 1},
    {"x": 10, "y": 20, "flags": 1 << 21, "ret_val": 0},
    {"x": 3, "y": 9, "flags": 1 << 20, "ret_val": 7},
    {"x": 4, "y": 8, "flags": 1 << 22, "ret_val": 8},
    {"x": 0xFFFFFFFF, "y": 0x80000000, "flags": 0xFFFFFFFF, "ret_val": 0xABCDEF01},
]


def make_case(rng):
    return {
        "x": rng.randrange(1 << 32),
        "y": rng.randrange(1 << 32),
        "flags": rng.choice([rng.randrange(1 << 32), (rng.randrange(1 << 32)) ^ (1 << 21)]),
        "ret_val": rng.randrange(1 << 32),
    }


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", default=os.environ.get("D2_GAME_EXE", ""))
    ap.add_argument("--count", type=int, default=30)
    ap.add_argument("--seed", type=int, default=524)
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
    results = []
    fails = []
    for idx, case in enumerate(cases):
        actual = run_case(machine, case)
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
    print(f"PASS: client_walk_path_to ({len(cases)} cases, {len(MUTATIONS)} mutants)")


if __name__ == "__main__":
    main()
