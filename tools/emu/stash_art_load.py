# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00489e50 (stash_art_load) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python stash_art_load.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_00489e50

FUN_00489e50 (0x00489e50..0x00489ed8, 137 bytes) loads the stash panel art,
no argument. It clears 0x7bcaf0 and returns when 0x7bcc2c is already set.
Otherwise it builds the path of DATA/GLOBAL/ui/panel/bank in a 0x104-byte
stack buffer with FUN_00413a40 and stores the cel FUN_004788b0(ECX path,
EDX 0) in 0x7bcc2c. When FUN_00408f20() says the game is expansion, it does
the same for TradeStash and stores that cel in 0x7bcc3c. The callees are
stubbed and recorded.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_EBP, UC_X86_REG_ECX, UC_X86_REG_EDX

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
LIMIT = 4000
SEED = 717
NAME = "stash_art_load"

FUNC = 0x00489E50
MAKE_PATH = 0x00413A40
LOAD_CEL = 0x004788B0
EXPANSION = 0x00408F20
CLEARED = 0x007BCAF0
BANK = 0x007BCC2C
TRADE = 0x007BCC3C


def frame_pointer(engine, value):
    offset = value - engine.mu.reg_read(UC_X86_REG_EBP)
    labels = {
        -0x104: "frame-0x104",
    }
    return labels.get(offset, value)


class Rig:
    def __init__(self, machine):
        self.machine = machine
        self.case = None
        self.calls = []
        self.loads = 0
        machine.hook(MAKE_PATH, self._path, 0)
        machine.hook(LOAD_CEL, self._load, 0)
        machine.hook(EXPANSION, self._expansion, 0)

    def reset(self, case):
        self.case = case
        self.calls = []
        self.loads = 0

    def _path(self, e):
        self.calls.append(("path", frame_pointer(e, e.arg(0)), e.arg(1), e.arg(2), e.arg(3)))
        return 0

    def _load(self, e):
        self.calls.append(("load", frame_pointer(e, e.mu.reg_read(UC_X86_REG_ECX)),
                           e.mu.reg_read(UC_X86_REG_EDX)))
        cel = self.case["cels"][self.loads]
        self.loads += 1
        return cel

    def _expansion(self, e):
        self.calls.append(("expansion",))
        return self.case["expansion"]


RIG = None


def setup(machine):
    global RIG
    RIG = Rig(machine)


def run_case(machine, case):
    rig = RIG
    rig.reset(case)
    machine.w32(CLEARED, 0xEEEEEEEE)
    machine.w32(BANK, case["bank"])
    machine.w32(TRADE, case["trade"])
    machine.call(FUNC, limit=LIMIT, require_return=True)
    return (machine.r32(CLEARED), machine.r32(BANK), machine.r32(TRADE)), list(rig.calls)


def model(case, bank_name=0x6D9D28, trade_name=0x6D9D10, expansion_loads=True):
    calls = []
    bank, trade = case["bank"], case["trade"]
    if bank == 0:
        calls.append(("path", "frame-0x104", 0x104, bank_name, 0x6D4118))
        calls.append(("load", "frame-0x104", 0))
        bank = case["cels"][0]
        calls.append(("expansion",))
        if case["expansion"] != 0 and expansion_loads:
            calls.append(("path", "frame-0x104", 0x104, trade_name, 0x6D4118))
            calls.append(("load", "frame-0x104", 0))
            trade = case["cels"][1]
    return (0, bank, trade), calls


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "bank_name_tradestash":
        return model(case, bank_name=0x6D9D10)
    if name == "trade_name_bank":
        return model(case, trade_name=0x6D9D28)
    if name == "expansion_ignored":
        return model(case, expansion_loads=False)
    if name == "reload_when_loaded":
        return model(dict(case, bank=0))
    raise ValueError(name)


MUTATIONS = {
    "bank_name_tradestash": "TradeStash loaded as the bank art",
    "trade_name_bank": "bank loaded again as the trade art",
    "expansion_ignored": "TradeStash never loaded in expansion",
    "reload_when_loaded": "art loaded again when 0x7bcc2c is set",
}

FIXED_CASES = [
    {"bank": 0, "trade": 0, "expansion": 0, "cels": [0x1111, 0x2222]},
    {"bank": 0, "trade": 0, "expansion": 1, "cels": [0x1111, 0x2222]},
    {"bank": 0, "trade": 0x99, "expansion": 1, "cels": [0x3333, 0x4444]},
    {"bank": 5, "trade": 0, "expansion": 1, "cels": [0x1111, 0x2222]},
    {"bank": 5, "trade": 6, "expansion": 0, "cels": [0x1111, 0x2222]},
    {"bank": 0, "trade": 0, "expansion": 2, "cels": [0, 0x2222]},
]


def make_case(rng):
    return {"bank": rng.choice([0, 0, 0, 5]), "trade": rng.choice([0, 6]),
            "expansion": rng.choice([0, 1]), "cels": [rng.randrange(1 << 32), rng.randrange(1 << 32)]}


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
