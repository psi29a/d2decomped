# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_005b4b60 (diablo_spawn) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python diablo_spawn.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_005b4b60

FUN_005b4b60 (0x005b4b60..0x005b4bdc, 125 bytes) places Diablo, fastcall
ECX, EDX and three stack words (ret 0xc). It tries FUN_005b2f20(first,
second, 0xf3, 1, -1, 0); failing that, the same with 5 instead of -1, then
with 0xa. The first non-null unit gets flags +0xc4 |= 0x3000000, and the
third stack word's byte +0x11 is set to 1. When all three fail nothing
changes.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
LIMIT = 4000
SEED = 690
NAME = "diablo_spawn"

FUNC = 0x005B4B60
PLACE = 0x005B2F20

STATE = {}
CALLS = []


def on_place(e):
    radius = e.arg(4)
    CALLS.append(("place", e.mu.reg_read(UC_X86_REG_ECX) == STATE["ecx"],
                  e.mu.reg_read(UC_X86_REG_EDX) == STATE["edx"],
                  e.arg(0) == STATE["first"], e.arg(1) == STATE["second"],
                  e.arg(2), e.arg(3), radius, e.arg(5)))
    which = STATE["order"].get(radius)
    return STATE["units"][which] if which is not None and STATE["ok"][which] else 0


def setup(machine):
    machine.hook(PLACE, on_place, 6)


def run_case(machine, case):
    CALLS.clear()
    a, b = machine.alloc(0x10), machine.alloc(0x10)
    first, second, third = machine.alloc(0x10), machine.alloc(0x10), machine.alloc(0x20)
    units = [machine.alloc(0x100) for _ in range(3)]
    for u in units:
        machine.w32(u + 0xC4, case["flags"])
    machine.mu.mem_write(third + 0x11, b"\xee")
    STATE.update(ecx=a, edx=b, first=first, second=second, units=units, ok=case["ok"],
                 order={0xFFFFFFFF: 0, 5: 1, 10: 2})
    machine.call(FUNC, first, second, third, ecx=a, edx=b, limit=LIMIT, require_return=True)
    return ([machine.r32(u + 0xC4) for u in units], machine.read(third + 0x11, 1)[0]), list(CALLS)


def model(case, radii=(0xFFFFFFFF, 5, 10), cls=0xF3, bits=0x3000000):
    calls = []
    flags = [case["flags"]] * 3
    mark = 0xEE
    for i, radius in enumerate(radii):
        calls.append(("place", True, True, True, True, cls, 1, radius, 0))
        if case["ok"][i]:
            flags[i] = (case["flags"] | bits) & 0xFFFFFFFF
            mark = 1
            break
    return (flags, mark), calls


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "second_radius_4":
        return model(case, radii=(0xFFFFFFFF, 4, 10))
    if name == "class_0xf2":
        return model(case, cls=0xF2)
    if name == "flags_0x1000000":
        return model(case, bits=0x1000000)
    if name == "third_radius_skipped":
        return model(case, radii=(0xFFFFFFFF, 5))
    raise ValueError(name)


MUTATIONS = {
    "second_radius_4": "second try within 4 instead of 5",
    "class_0xf2": "class 0xf2 placed instead of Diablo (0xf3)",
    "flags_0x1000000": "only flag 0x1000000 set on the placed unit",
    "third_radius_skipped": "third try within 10 never made",
}

FIXED_CASES = [
    {"ok": [True, False, False], "flags": 0},
    {"ok": [False, True, False], "flags": 0x40},
    {"ok": [False, False, True], "flags": 0xFFFFFFFF},
    {"ok": [False, False, False], "flags": 5},
    {"ok": [True, True, True], "flags": 0x3000000},
    {"ok": [False, True, True], "flags": 0xFCFFFFFF},
]


def make_case(rng):
    return {"ok": [rng.random() < 0.4 for _ in range(3)], "flags": rng.randrange(1 << 32)}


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
