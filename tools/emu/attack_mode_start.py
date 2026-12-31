# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0057fef0 (attack_mode_start) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python attack_mode_start.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_0057fef0

FUN_0057fef0 (0x0057fef0..0x0057ff61, 114 bytes) starts an attack mode:
fastcall game ECX, unit EDX, two stack words (ret 8). It calls
FUN_00553570(first), FUN_00620c10(unit, second), FUN_005533d0(unit),
FUN_00553990(game, unit) and FUN_005539b0(game, unit), clears bit 0x40 of
the unit's flags (+0xc4) when the unit is not null, then calls
FUN_0056faf0(game, unit). The callees are stubbed and recorded.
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
SEED = 678
NAME = "attack_mode_start"

FUNC = 0x0057FEF0
HOLD = 0x40

STATE = {}
CALLS = []


def ecx(e):
    return e.mu.reg_read(UC_X86_REG_ECX)


def edx(e):
    return e.mu.reg_read(UC_X86_REG_EDX)


def flags_now(e):
    return e.r32(STATE["unit"] + 0xC4) if STATE["unit"] else None


def on_553570(e):
    CALLS.append(("553570", e.arg(0) == STATE["first"]))
    return 0


def on_620c10(e):
    CALLS.append(("620c10", e.arg(0) == STATE["unit"], e.arg(1) == STATE["second"]))
    return 0


def on_5533d0(e):
    CALLS.append(("5533d0", ecx(e) == STATE["unit"]))
    return 0


def on_553990(e):
    CALLS.append(("553990", ecx(e) == STATE["game"], edx(e) == STATE["unit"]))
    return 0


def on_5539b0(e):
    CALLS.append(("5539b0", ecx(e) == STATE["game"], edx(e) == STATE["unit"], flags_now(e)))
    return 0


def on_56faf0(e):
    CALLS.append(("56faf0", ecx(e) == STATE["game"], edx(e) == STATE["unit"], flags_now(e)))
    return 0


def setup(machine):
    machine.hook(0x00553570, on_553570, 1)
    machine.hook(0x00620C10, on_620c10, 2)
    machine.hook(0x005533D0, on_5533d0, 0)
    machine.hook(0x00553990, on_553990, 0)
    machine.hook(0x005539B0, on_5539b0, 0)
    machine.hook(0x0056FAF0, on_56faf0, 0)


def run_case(machine, case):
    CALLS.clear()
    game = machine.alloc(0x40)
    unit = machine.alloc(0x100) if case["unit"] else 0
    first = machine.alloc(0x10)
    second = machine.alloc(0x10)
    if unit:
        machine.w32(unit + 0xC4, case["flags"])
    STATE.update(game=game, unit=unit, first=first, second=second)
    machine.call(FUNC, first, second, ecx=game, edx=unit, limit=LIMIT, require_return=True)
    return (machine.r32(unit + 0xC4) if unit else None), list(CALLS)


def model(case, mask=HOLD, clear=True, set_bit=False):
    flags = case["flags"]
    has = case["unit"]
    calls = [("553570", True), ("620c10", True, True), ("5533d0", True), ("553990", True, True),
             ("5539b0", True, True, flags if has else None)]
    after = flags
    if has and clear:
        after = (flags | mask) if set_bit else (flags & ~mask)
        after &= 0xFFFFFFFF
    calls.append(("56faf0", True, True, after if has else None))
    return (after if has else None), calls


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "bit_0x20":
        return model(case, mask=0x20)
    if name == "no_clear":
        return model(case, clear=False)
    if name == "bit_set":
        return model(case, set_bit=True)
    raise ValueError(name)


MUTATIONS = {
    "bit_0x20": "bit 0x20 cleared instead of 0x40",
    "no_clear": "flag bit 0x40 left set",
    "bit_set": "flag bit 0x40 set instead of cleared",
}

FIXED_CASES = [
    {"unit": True, "flags": 0x40},
    {"unit": True, "flags": 0xFFFFFFFF},
    {"unit": True, "flags": 0},
    {"unit": True, "flags": 0x20},
    {"unit": False, "flags": 0x40},
    {"unit": True, "flags": 0x41},
]


def make_case(rng):
    return {"unit": rng.random() < 0.8,
            "flags": rng.choice([0, 0x40, 0x20, 0x60, 0xFFFFFFFF, rng.randrange(1 << 32)])}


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
