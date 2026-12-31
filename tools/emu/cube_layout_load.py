# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0048a4b0 (cube_layout_load) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python cube_layout_load.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_0048a4b0

FUN_0048a4b0 (0x0048a4b0..0x0048a4ff, 80 bytes) takes no argument. It clears
DAT_007bcaf0, and when DAT_007bcc30 is 0 it formats
"%s\\ui\\panel\\supertransmogrifier" with "DATA\\GLOBAL" into a 0x104-byte
local through FUN_00413a40, loads it with FUN_004788b0(path, 0) and stores
the result in DAT_007bcc30.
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
SEED = 592
NAME = "cube_layout_load"

FUNC = 0x0048A4B0
FORMAT = 0x00413A40
LOAD = 0x004788B0
CACHE = 0x007BCC30
OTHER = 0x007BCAF0


class Rig:
    def __init__(self, machine):
        self.calls = []
        self.result = 0
        machine.hook(FORMAT, self._format, 0)
        machine.hook(LOAD, self._load, 0)

    def _buffer(self, e, p):
        local = e.mu.reg_read(UC_X86_REG_EBP) - 0x104
        return "local buffer" if p == local else p

    def _format(self, e):
        self.calls.append(("format", self._buffer(e, e.arg(0)), e.arg(1), e.cstr(e.arg(2)), e.cstr(e.arg(3))))
        return 0

    def _load(self, e):
        self.calls.append(("load", self._buffer(e, e.mu.reg_read(UC_X86_REG_ECX)), e.mu.reg_read(UC_X86_REG_EDX)))
        return self.result


RIG = None


def setup(machine):
    global RIG
    RIG = Rig(machine)


def run_case(machine, case):
    rig = RIG
    rig.calls = []
    rig.result = case["loaded"]
    machine.w32(CACHE, case["cached"])
    machine.w32(OTHER, 0x12345678)
    machine.call(FUNC, limit=LIMIT, require_return=True)
    return rig.calls, machine.r32(CACHE), machine.r32(OTHER)


def model(case, reload=False, clear_other=True, path="%s\\ui\\panel\\supertransmogrifier", root="DATA\\GLOBAL"):
    calls = []
    cached = case["cached"]
    if cached == 0 or reload:
        calls.append(("format", "local buffer", 0x104, path, root))
        calls.append(("load", "local buffer", 0))
        cached = case["loaded"]
    return calls, cached, 0 if clear_other else 0x12345678


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "reload":
        return model(case, reload=True)
    if name == "keep_other":
        return model(case, clear_other=False)
    if name == "merc_path":
        return model(case, path="%s\\ui\\merc\\supertransmogrifier")
    if name == "root_data":
        return model(case, root="DATA")
    raise ValueError(name)


MUTATIONS = {
    "reload": "layout loaded again when already cached",
    "keep_other": "DAT_007bcaf0 not cleared",
    "merc_path": "merc panel path formatted",
    "root_data": "root DATA used instead of DATA\\GLOBAL",
}

FIXED_CASES = [
    {"cached": 0, "loaded": 0x20001000},
    {"cached": 0x20002000, "loaded": 0x20001000},
    {"cached": 0, "loaded": 0},
]


def make_case(rng):
    return {"cached": rng.choice([0, 0, 0x20003000]), "loaded": rng.choice([0, 0x20004000 + 16 * rng.randrange(0, 50)])}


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
