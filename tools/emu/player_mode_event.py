# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_005811d0 (player_mode_event) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python player_mode_event.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_005811d0

FUN_005811d0 (0x005811d0..0x0058121f, 80 bytes) is fastcall with a context in
ECX and a unit in EDX, plus two stack words (ret 8). The mode is the dword
at unit +0x10, or 0 for a null unit. When the handler at 0x732c10 + 4 * mode
is non-null it is called with EDX = unit and the two stack words; when that
handler answers 2, FUN_00581020 is called with ECX = context, EDX = unit and
the same two stack words.
"""
import argparse
import functools
import hashlib
import os
import random
from pathlib import Path

import emu
import struct

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
LIMIT = 2000
SEED = 593
NAME = "player_mode_event"

FUNC = 0x005811D0
TABLE = 0x00732C10
FOLLOW = 0x00581020
MODES = 20


class Rig:
    def __init__(self, machine):
        self.calls = []
        self.unit = 0
        self.ctx = 0
        self.answer = 0
        self.stubs = {}
        for ans in range(0, 4):
            stub = machine.alloc(8)
            machine.mu.mem_write(stub, b"\xb8" + struct.pack("<I", ans) + b"\xc2\x08\x00")
            self.stubs[ans] = stub
            machine.hook(stub, functools.partial(self._handler, ans), 2)
        machine.hook(FOLLOW, self._follow, 2)

    def _handler(self, handler, e):
        self.calls.append(("handler", ("handler stub", handler), e.mu.reg_read(UC_X86_REG_EDX) == self.unit and (self.unit != 0 or e.mu.reg_read(UC_X86_REG_EDX) == 0),
                           e.arg(0), e.arg(1)))
        return self.answer

    def _follow(self, e):
        self.calls.append(("follow", e.mu.reg_read(UC_X86_REG_ECX) == self.ctx,
                           e.mu.reg_read(UC_X86_REG_EDX) == self.unit and (self.unit != 0 or e.mu.reg_read(UC_X86_REG_EDX) == 0),
                           e.arg(0), e.arg(1)))
        return 0


RIG = None


def setup(machine):
    global RIG
    RIG = Rig(machine)


def run_case(machine, case):
    rig = RIG
    rig.calls = []
    rig.answer = case["answer"]
    rig.ctx = machine.alloc(0x10)
    rig.unit = 0 if case["null_unit"] else machine.alloc(0x20)
    if rig.unit:
        machine.w32(rig.unit + 0x10, case["mode"])
    for m in range(MODES):
        h = case["handlers"][m]
        machine.w32(TABLE + 4 * m, 0 if h is None else rig.stubs[h])
    machine.call(FUNC, case["a"], case["b"], ecx=rig.ctx, edx=rig.unit, limit=LIMIT, require_return=True)
    return rig.calls


def model(case, follow_on=2, null_mode=0):
    mode = null_mode if case["null_unit"] else case["mode"]
    h = case["handlers"][mode]
    if h is None:
        return []
    calls = [("handler", ("handler stub", h), True, case["a"], case["b"])]
    if case["answer"] == follow_on:
        calls.append(("follow", True, True, case["a"], case["b"]))
    return calls


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "follow_on_1":
        return model(case, follow_on=1)
    if name == "null_mode_1":
        return model(case, null_mode=1)
    if name == "no_follow":
        return model(case, follow_on=-1)
    if name == "wrong_handler":
        calls = model(case)
        return [(c[0], ("handler stub", (c[1][1] + 1) % 4), *c[2:]) if c[0] == "handler" else c for c in calls]
    raise ValueError(name)


MUTATIONS = {
    "follow_on_1": "FUN_00581020 called when the handler answers 1",
    "null_mode_1": "null unit treated as mode 1",
    "no_follow": "FUN_00581020 never called",
    "wrong_handler": "a different mode handler is called",
}


def handlers(default=1, **over):
    hs = [default] * MODES
    for k, v in over.items():
        hs[int(k[1:])] = v
    return hs


FIXED_CASES = [
    {"null_unit": False, "mode": 3, "handlers": handlers(), "answer": 2, "a": 1, "b": 2},
    {"null_unit": False, "mode": 3, "handlers": handlers(), "answer": 1, "a": 1, "b": 2},
    {"null_unit": False, "mode": 4, "handlers": handlers(m4=None), "answer": 2, "a": 5, "b": 6},
    {"null_unit": True, "mode": 0, "handlers": handlers(), "answer": 2, "a": 7, "b": 8},
    {"null_unit": True, "mode": 0, "handlers": handlers(m0=None, m1=2), "answer": 2, "a": 7, "b": 8},
    {"null_unit": False, "mode": 0, "handlers": handlers(), "answer": 0, "a": 9, "b": 10},
    {"null_unit": False, "mode": 7, "handlers": handlers(), "answer": 3, "a": 0, "b": 0xFFFFFFFF},
]


def make_case(rng):
    hs = [rng.choice([None, 0, 1, 2, 3]) for _ in range(MODES)]
    return {"null_unit": rng.random() < 0.2, "mode": rng.randrange(0, MODES), "handlers": hs,
            "answer": rng.randrange(0, 4), "a": rng.randrange(0, 100), "b": rng.randrange(0, 100)}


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
