# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0061b6f0 (room2_near_enter) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python room2_near_enter.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_0061b6f0

FUN_0061b6f0 (0x0061b6f0..0x0061b72f, 64 bytes) is fastcall: ECX the old
room2, EDX the new room2. When the two are equal it returns. When the new
room2 is not null it calls FUN_0061b490 with EDI the new room2 and BL 0.
When the old room2 is not null and its u16 counter at +0xc is not 0, it
decrements that counter, calls the callback stored at 0x00744394
(FUN_0061b530) with ECX the old room2, and tail-jumps to FUN_0061b5b0 with
ECX the old room2 and DL 1. The callees are stubbed and recorded.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_EBX, UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EDI

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x0061B6F0
WALK_NEW = 0x0061B490
CALLBACK = 0x0061B530
LOWER = 0x0061B5B0
LIMIT = 2000

CALLS = []


def on_walk(e):
    CALLS.append(("walk", e.mu.reg_read(UC_X86_REG_EDI), e.mu.reg_read(UC_X86_REG_EBX) & 0xFF))
    return 0


def on_callback(e):
    ecx = e.mu.reg_read(UC_X86_REG_ECX)
    CALLS.append(("callback", ecx, e.r16(ecx + 0x0C)))
    return 0


def on_lower(e):
    CALLS.append(("lower", e.mu.reg_read(UC_X86_REG_ECX), e.mu.reg_read(UC_X86_REG_EDX) & 0xFF))
    return 0


def run_case(machine, case):
    CALLS.clear()
    old = machine.alloc(0x20)
    new = old if case["same"] else machine.alloc(0x20)
    machine.mu.mem_write(old + 0x0C, (case["counter"] & 0xFFFF).to_bytes(2, "little"))
    machine.call(FUNC, ecx=0 if case["old_null"] else old, edx=0 if case["new_null"] else new,
                 limit=LIMIT, require_return=True)
    return old, new, int.from_bytes(machine.read(old + 0x0C, 2), "little"), list(CALLS)


def model(case, old, new, step=1, dl=1, bl=0):
    if not case["old_null"] and not case["new_null"] and case["same"]:
        return case["counter"], []
    if case["old_null"] and case["new_null"]:
        return case["counter"], []
    calls = []
    if not case["new_null"]:
        calls.append(("walk", new, bl))
    counter = case["counter"]
    if case["old_null"] or counter == 0:
        return counter, calls
    counter = (counter - step) & 0xFFFF
    calls.append(("callback", old, counter))
    calls.append(("lower", old, dl))
    return counter, calls


def predict(case):
    old, new, _, _ = case["_run"]
    return model(case, old, new)


def mutated_predict(name, case):
    old, new, _, _ = case["_run"]
    if name == "step_2":
        return model(case, old, new, step=2)
    if name == "dl_0":
        return model(case, old, new, dl=0)
    if name == "bl_1":
        return model(case, old, new, bl=1)
    if name == "swap_rooms":
        swapped = dict(case, old_null=case["new_null"], new_null=case["old_null"])
        return model(swapped, new, old)
    raise ValueError(name)


MUTATIONS = {
    "step_2": "the +0xc counter lowered by 2",
    "dl_0": "FUN_0061b5b0 called with DL 0",
    "bl_1": "FUN_0061b490 called with BL 1",
    "swap_rooms": "old and new room2 swapped",
}

FIXED_CASES = [
    {"same": False, "old_null": False, "new_null": False, "counter": 3},
    {"same": True, "old_null": False, "new_null": False, "counter": 3},
    {"same": False, "old_null": False, "new_null": True, "counter": 3},
    {"same": False, "old_null": True, "new_null": False, "counter": 3},
    {"same": False, "old_null": True, "new_null": True, "counter": 3},
    {"same": False, "old_null": False, "new_null": False, "counter": 0},
    {"same": False, "old_null": False, "new_null": True, "counter": 1},
    {"same": False, "old_null": False, "new_null": False, "counter": 0xFFFF},
]


def make_case(rng):
    return {"same": rng.randrange(5) == 0, "old_null": rng.randrange(5) == 0,
            "new_null": rng.randrange(5) == 0, "counter": rng.choice([0, 1, 2, rng.randrange(0x10000)])}


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", default=os.environ.get("D2_GAME_EXE", ""))
    ap.add_argument("--count", type=int, default=30)
    ap.add_argument("--seed", type=int, default=560)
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
    machine.hook(WALK_NEW, on_walk, 0)
    machine.hook(CALLBACK, on_callback, 0)
    machine.hook(LOWER, on_lower, 0)
    results = []
    fails = []
    for idx, case in enumerate(cases):
        run = run_case(machine, case)
        case["_run"] = run
        actual = (run[2], run[3])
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
    print(f"PASS: room2_near_enter ({len(cases)} cases, {len(MUTATIONS)} mutants)")


if __name__ == "__main__":
    main()
