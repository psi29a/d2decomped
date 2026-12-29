# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0056dde0 (skill_missile_args) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python skill_missile_args.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_0056dde0

FUN_0056dde0 (0x0056dde0..0x0056de37, 88 bytes) is a fastcall-like wrapper with
six stack arguments (ret 0x18). It preserves ECX, builds a 9-dword parameter
block on the stack from (EDX, s3, s4, s1, s2, 0, s5, 0, s6), calls FUN_0056dcc0
with ECX unchanged and EDX pointing to that block, and returns its EAX.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x0056DDE0
CALLEE = 0x0056DCC0
LIMIT = 2000


class Rig:
    def __init__(self, machine):
        self.calls = []
        self.ret_val = 0
        machine.hook(CALLEE, self._on_callee, 0)

    def reset(self, ret_val):
        self.calls = []
        self.ret_val = ret_val

    def _on_callee(self, e):
        ecx = e.mu.reg_read(UC_X86_REG_ECX)
        edx = e.mu.reg_read(UC_X86_REG_EDX)
        block = tuple(e.r32(edx + 4 * i) for i in range(9))
        self.calls.append((ecx, block))
        return self.ret_val


def run_case(machine, rig, case):
    rig.reset(case["ret_val"])
    eax = machine.call(
        FUNC,
        case["s1"], case["s2"], case["s3"], case["s4"], case["s5"], case["s6"],
        ecx=case["ecx"],
        edx=case["edx"],
        limit=LIMIT,
        require_return=True,
    )
    return eax, rig.calls


def predict(case):
    block = (
        case["edx"],
        case["s3"],
        case["s4"],
        case["s1"],
        case["s2"],
        0,
        case["s5"],
        0,
        case["s6"],
    )
    return case["ret_val"], [(case["ecx"], block)]


def mutated_predict(name, case):
    ret, calls = predict(case)
    ecx, block = calls[0]
    b = list(block)
    if name == "swap_s1_s2":
        b[3], b[4] = b[4], b[3]
    elif name == "swap_s3_s4":
        b[1], b[2] = b[2], b[1]
    elif name == "drop_edx":
        b[0] = 0
    elif name == "zero_s5":
        b[6] = 0
    elif name == "zero_s6":
        b[8] = 0
    elif name == "wrong_return":
        ret ^= 1
    elif name == "clobber_ecx":
        ecx = 0
    return ret, [(ecx, tuple(b))]


MUTATIONS = {
    "swap_s1_s2": "s1 and s2 swapped in block slots +0x0c/+0x10",
    "swap_s3_s4": "s3 and s4 swapped in block slots +0x04/+0x08",
    "drop_edx": "incoming EDX not stored at block slot +0x00",
    "zero_s5": "s5 not stored at block slot +0x18",
    "zero_s6": "s6 not stored at block slot +0x20",
    "wrong_return": "callee return value not forwarded",
    "clobber_ecx": "incoming ECX not forwarded to callee",
}

FIXED_CASES = [
    {"ecx": 0x11111111, "edx": 0x22222222, "s1": 1, "s2": 2, "s3": 3, "s4": 4, "s5": 5, "s6": 6, "ret_val": 0xABCDEF01},
    {"ecx": 0x0, "edx": 0xFFFFFFFF, "s1": 0x10, "s2": 0x20, "s3": 0x30, "s4": 0x40, "s5": 0x50, "s6": 0x60, "ret_val": 0},
]


def make_case(rng):
    return {
        "ecx": rng.randrange(1 << 32),
        "edx": rng.randrange(1 << 32),
        "s1": rng.randrange(1 << 32),
        "s2": rng.randrange(1 << 32),
        "s3": rng.randrange(1 << 32),
        "s4": rng.randrange(1 << 32),
        "s5": rng.randrange(1 << 32),
        "s6": rng.randrange(1 << 32),
        "ret_val": rng.randrange(1 << 32),
    }


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", default=os.environ.get("D2_GAME_EXE", ""))
    ap.add_argument("--count", type=int, default=30)
    ap.add_argument("--seed", type=int, default=467)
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
    rig = Rig(machine)
    actuals = []
    fails = []
    for idx, case in enumerate(cases):
        actual = run_case(machine, rig, case)
        exp = predict(case)
        actuals.append((case, actual))
        if actual != exp:
            fails.append(f"case {idx}: got {actual!r} != exp {exp!r}")

    if args.mutation_check and not fails:
        for mname, desc in MUTATIONS.items():
            if not any(mutated_predict(mname, c) != a for c, a in actuals):
                fails.append(f"mutant escaped: {mname} ({desc})")

    if fails:
        for line in fails:
            print("FAIL:", line)
        raise SystemExit(1)
    print(f"PASS: skill_missile_args ({len(cases)} cases, {len(MUTATIONS)} mutants)")


if __name__ == "__main__":
    main()
