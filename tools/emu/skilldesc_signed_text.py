# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_004e73e0 (skilldesc_signed_text) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python skilldesc_signed_text.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_004e73e0

FUN_004e73e0 (0x004e73e0..0x004e7426, 71 bytes): EAX a signed value, two
stack arguments (ret 8), the first a destination and the second a flag.
When the flag is nonzero and the value is >= 0 it formats the value with
"+%d" into a 0x20-byte stack buffer, otherwise with "%d" (wsprintfA). It
then calls FUN_00526320 with ECX the destination, EDX the buffer and 0x20
on the stack, and returns 1.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x004E73E0
APPEND = 0x00526320
LIMIT = 5000
M32 = 0xFFFFFFFF

CALLS = []


def on_append(e):
    text = e.cstr(e.mu.reg_read(UC_X86_REG_EDX))
    CALLS.append((e.mu.reg_read(UC_X86_REG_ECX), text, e.arg(0)))
    return 0


def run_case(machine, case):
    CALLS.clear()
    dest = case["dest"]
    eax = machine.call(FUNC, dest, case["flag"], regs={"eax": case["value"] & M32},
                       limit=LIMIT, require_return=True)
    return eax, list(CALLS)


def signed(v):
    v &= M32
    return v - (1 << 32) if v & 0x80000000 else v


def model(case, plus_when_negative=False, ignore_flag=False, size=0x20, ret=1):
    v = signed(case["value"])
    plus = case["flag"] != 0 or ignore_flag
    if plus_when_negative:
        use_plus = plus and v < 0
    else:
        use_plus = plus and v >= 0
    text = f"+{v}" if use_plus else f"{v}"
    return ret, [(case["dest"], text, size)]


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "plus_when_negative":
        return model(case, plus_when_negative=True)
    if name == "flag_ignored":
        return model(case, ignore_flag=True)
    if name == "size_zero":
        return model(case, size=0)
    if name == "returns_zero":
        return model(case, ret=0)
    if name == "never_plus":
        v = signed(case["value"])
        return 1, [(case["dest"], f"{v}", 0x20)]
    raise ValueError(name)


MUTATIONS = {
    "plus_when_negative": "the plus sign used for negative values",
    "flag_ignored": "the plus sign added even when the flag is 0",
    "size_zero": "FUN_00526320 called with size 0",
    "returns_zero": "returns 0 instead of 1",
    "never_plus": "always formatted with %d",
}

FIXED_CASES = [
    {"value": 5, "flag": 1, "dest": 0x1000},
    {"value": 5, "flag": 0, "dest": 0x1000},
    {"value": 0, "flag": 1, "dest": 0x2000},
    {"value": M32, "flag": 1, "dest": 0x2000},
    {"value": 0x80000000, "flag": 1, "dest": 0x3000},
    {"value": 0x7FFFFFFF, "flag": 7, "dest": 0x3000},
    {"value": 123456, "flag": 0, "dest": 0x4000},
    {"value": -42 & M32, "flag": 0, "dest": 0x4000},
]


def make_case(rng):
    return {"value": rng.randrange(1 << 32), "flag": rng.choice([0, 1, 2, 0xFFFFFFFF]),
            "dest": rng.randrange(1 << 32)}


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", default=os.environ.get("D2_GAME_EXE", ""))
    ap.add_argument("--count", type=int, default=30)
    ap.add_argument("--seed", type=int, default=574)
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
    machine.hook(APPEND, on_append, 1)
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
    print(f"PASS: skilldesc_signed_text ({len(cases)} cases, {len(MUTATIONS)} mutants)")


if __name__ == "__main__":
    main()
