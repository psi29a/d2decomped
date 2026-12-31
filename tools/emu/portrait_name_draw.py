# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00493b00 (portrait_name_draw) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python portrait_name_draw.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_00493b00

FUN_00493b00 (0x00493b00..0x00493b4e, 79 bytes) takes the unit in EAX and two
stack words (ret 8), an x and a y. A null unit does nothing. Otherwise a
0x40-byte local is zeroed, unit_label_text FUN_00464a60(unit, 0x20) gives the
name, FUN_00526790 copies up to 0x20 units of it into the local, the local's
last word is cleared, and FUN_00492fa0(x, y, 0) draws the local (ESI).
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_ESI

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
LIMIT = 4000
SEED = 588
NAME = "portrait_name_draw"

FUNC = 0x00493B00
LABEL = 0x00464A60
DRAW = 0x00492FA0


class Rig:
    def __init__(self, machine):
        self.case = None
        self.calls = []
        self.unit = 0
        self.text = machine.alloc(0x80)
        machine.hook(LABEL, self._label, 0)
        machine.hook(DRAW, self._draw, 3)

    def _label(self, e):
        self.calls.append(("label", e.mu.reg_read(UC_X86_REG_ECX) == self.unit, e.arg(0)))
        return self.text

    def _draw(self, e):
        buf = e.mu.reg_read(UC_X86_REG_ESI)
        units = [e.r16(buf + 2 * i) for i in range(0x20)]
        self.calls.append(("draw", e.arg(0), e.arg(1), e.arg(2), units))
        return 0


RIG = None


def setup(machine):
    global RIG
    RIG = Rig(machine)


def run_case(machine, case):
    rig = RIG
    rig.case = case
    rig.calls = []
    rig.unit = 0 if case["null_unit"] else machine.alloc(0x20)
    raw = b"".join(u.to_bytes(2, "little") for u in case["text"]) + b"\0\0"
    machine.mu.mem_write(rig.text, raw)
    machine.call(FUNC, case["x"], case["y"], regs={"eax": rig.unit}, limit=LIMIT, require_return=True)
    return rig.calls


def model(case, limit=0x20, clear_last=True):
    if case["null_unit"]:
        return []
    units = list(case["text"][:limit])
    units += [0] * (0x20 - len(units))
    if clear_last:
        units[0x1F] = 0
    return [("label", True, limit), ("draw", case["x"], case["y"], 0, units)]


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "limit_10":
        return model(case, limit=0x10)
    if name == "null_draws":
        c = dict(case)
        c["null_unit"] = False
        return model(c)
    if name == "swap_xy":
        c = dict(case)
        c["x"], c["y"] = case["y"], case["x"]
        return model(c)
    raise ValueError(name)


MUTATIONS = {
    "limit_10": "0x10 characters asked instead of 0x20",
    "null_draws": "null unit still drawn",
    "swap_xy": "x and y swapped",
}

FIXED_CASES = [
    {"null_unit": True, "x": 10, "y": 20, "text": [65, 66]},
    {"null_unit": False, "x": 10, "y": 20, "text": [65, 66, 67]},
    {"null_unit": False, "x": 300, "y": 40, "text": []},
    {"null_unit": False, "x": 1, "y": 2, "text": [0x41 + (i % 26) for i in range(0x1F)]},
    {"null_unit": False, "x": 5, "y": 6, "text": [0x41 + (i % 26) for i in range(0x28)]},
]


def make_case(rng):
    n = rng.randrange(0, 0x24)
    return {"null_unit": rng.random() < 0.2, "x": rng.randrange(0, 800), "y": rng.randrange(0, 600),
            "text": [rng.randrange(0x41, 0x7B) for _ in range(n)]}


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
