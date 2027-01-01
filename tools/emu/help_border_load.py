# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00494320 (help_border_load) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python help_border_load.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_00494320

FUN_00494320 (0x00494320..0x004943a0, 129 bytes) takes no argument. It
loads the Help screen border cel: Menu\\800helpborder at 800x600
(FUN_004f5160 answers 2), else Menu\\helpborder. A border cel already in
DAT_007beeec is released first with FUN_00478a00 and the slot cleared.
The new cel, from FUN_004520c0(name) with the name in ECX, goes to
DAT_007beeec. An empty DAT_007beef0 gets Menu\\helpwhitebullet and an
empty DAT_007beef4 gets Menu\\helpyellowbullet.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
LIMIT = 20000
SEED = 701
NAME = "help_border_load"

FUNC = 0x00494320
SCREEN_MODE = 0x004F5160
CEL_RELEASE = 0x00478A00
CEL_LOAD = 0x004520C0
BORDER = 0x007BEEEC
WHITE = 0x007BEEF0
YELLOW = 0x007BEEF4
NAMES = {0x6D9EB0: "800helpborder", 0x6D9EA0: "helpborder",
         0x6D9E88: "helpwhitebullet", 0x6D9E70: "helpyellowbullet"}


class Rig:
    def __init__(self, machine):
        self.machine = machine
        self.case = None
        self.calls = []
        self.loads = 0
        machine.hook(SCREEN_MODE, self._mode, 0)
        machine.hook(CEL_RELEASE, self._release, 0)
        machine.hook(CEL_LOAD, self._load, 0)

    def _mode(self, engine):
        self.calls.append(("mode",))
        return self.case["mode"]

    def _release(self, engine):
        self.calls.append(("release", engine.mu.reg_read(UC_X86_REG_ECX), self.machine.r32(BORDER)))
        return 0

    def _load(self, engine):
        self.loads += 1
        name = engine.mu.reg_read(UC_X86_REG_ECX)
        self.calls.append(("load", NAMES.get(name, hex(name))))
        return 0x9000 + self.loads


RIG = None


def setup(machine):
    global RIG
    RIG = Rig(machine)


def run_case(machine, case):
    rig = RIG
    rig.case = case
    rig.calls = []
    rig.loads = 0
    machine.w32(BORDER, 0xB0B0 if case["border"] else 0)
    machine.w32(WHITE, 0xC0C0 if case["white"] else 0)
    machine.w32(YELLOW, 0xD0D0 if case["yellow"] else 0)
    machine.call(FUNC, limit=LIMIT, require_return=True)
    return (rig.calls, machine.r32(BORDER), machine.r32(WHITE) , machine.r32(YELLOW))


def model(case, wide=2):
    calls = [("mode",)]
    loads = 0
    if case["border"]:
        calls.append(("release", 0xB0B0, 0xB0B0))
    calls.append(("load", "800helpborder" if case["mode"] == wide else "helpborder"))
    loads += 1
    border = 0x9000 + loads
    white = 0xC0C0
    if not case["white"]:
        calls.append(("load", "helpwhitebullet"))
        loads += 1
        white = 0x9000 + loads
    yellow = 0xD0D0
    if not case["yellow"]:
        calls.append(("load", "helpyellowbullet"))
        loads += 1
        yellow = 0x9000 + loads
    return calls, border, white, yellow


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "wide_is_1":
        return model(case, wide=1)
    if name == "names_swapped":
        calls, border, white, yellow = model(case)
        calls = [(c[0], {"800helpborder": "helpborder", "helpborder": "800helpborder"}.get(c[1], c[1]))
                 if c[0] == "load" else c for c in calls]
        return calls, border, white, yellow
    if name == "release_always":
        if not case["border"]:
            calls, border, white, yellow = model(case)
            calls.insert(1, ("release", 0, 0))
            return calls, border, white, yellow
        return model(case)
    if name == "white_reloaded":
        if case["white"]:
            calls, border, white, yellow = model(case)
            calls.append(("load", "helpwhitebullet"))
            return calls, border, white, yellow
        return model(case)
    raise ValueError(name)


MUTATIONS = {
    "wide_is_1": "screen mode 1 taken as 800x600",
    "names_swapped": "800helpborder and helpborder swapped",
    "release_always": "release called with no border cel loaded",
    "white_reloaded": "white bullet loaded again when already present",
}

FIXED_CASES = [
    {"mode": 2, "border": False, "white": False, "yellow": False},
    {"mode": 2, "border": True, "white": True, "yellow": True},
    {"mode": 0, "border": False, "white": False, "yellow": False},
    {"mode": 1, "border": True, "white": False, "yellow": True},
    {"mode": 3, "border": False, "white": True, "yellow": False},
]


def make_case(rng):
    return {"mode": rng.randrange(0, 4), "border": rng.random() < 0.5,
            "white": rng.random() < 0.5, "yellow": rng.random() < 0.5}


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
