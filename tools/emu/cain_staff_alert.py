# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_005996c0 (cain_staff_alert) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python cain_staff_alert.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_005996c0

FUN_005996c0 (0x005996c0..0x005996ff, 64 bytes): ECX the quest record, EDX
the npc, three stack arguments (ret 0xc). Unless EDX is 0xf4 (Cain) it
returns 0. Otherwise it calls FUN_0065c310(arg1, 0xa, 1) and returns 1 when
that is 1. Otherwise it calls FUN_00599590 with ESI = arg0 and one stack
argument (a pointer to the high byte of the arg1 stack slot), and returns
1 when that returns nonzero in AL, else 0. The
callees are stubbed and recorded.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_EBP, UC_X86_REG_ESI

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x005996C0
BIT_TEST = 0x0065C310
PICK = 0x00599590
LIMIT = 2000

STATE = {}
CALLS = []


def on_bit(e):
    CALLS.append(("bit", e.arg(0), e.arg(1), e.arg(2)))
    return STATE["bit"]


def on_pick(e):
    pointer = e.arg(0)
    frame = e.mu.reg_read(UC_X86_REG_EBP)
    target = "arg1 high byte" if pointer == frame + 0xF else pointer
    CALLS.append(("pick", e.mu.reg_read(UC_X86_REG_ESI), target))
    return STATE["pick"]


def run_case(machine, case):
    CALLS.clear()
    STATE["bit"] = case["bit"]
    STATE["pick"] = case["pick"]
    eax = machine.call(FUNC, case["arg0"], case["arg1"], case["arg2"],
                       ecx=case["quest"], edx=case["npc"], limit=LIMIT, require_return=True)
    return eax & 0xFF, list(CALLS)


def model(case, npc=0xF4, quest=0xA, bitno=1, match=1, target="arg1 high byte"):
    if case["npc"] != npc:
        return 0, []
    calls = [("bit", case["arg1"], quest, bitno)]
    if case["bit"] == match:
        return 1, calls
    calls.append(("pick", case["arg0"], target))
    if case["pick"] & 0xFF:
        return 1, calls
    return 0, calls


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "npc_f5":
        return model(case, npc=0xF5)
    if name == "quest_b":
        return model(case, quest=0xB)
    if name == "bit_0":
        return model(case, bitno=0)
    if name == "bit_nonzero":
        return model(case, match=case["bit"]) if case["bit"] != 0 else model(case)
    if name == "wrong_output_pointer":
        return model(case, target="arg0 high byte")
    if name == "args_swapped":
        swapped = dict(case, arg0=case["arg1"], arg1=case["arg0"])
        return model(swapped)
    raise ValueError(name)


MUTATIONS = {
    "npc_f5": "npc 0xf5 treated as Cain",
    "quest_b": "quest 0xb tested instead of 0xa",
    "bit_0": "bit 0 tested instead of bit 1",
    "bit_nonzero": "any nonzero bit result treated as 1",
    "args_swapped": "arg0 and arg1 swapped",
    "wrong_output_pointer": "FUN_00599590 given a pointer into arg0 instead of arg1",
}

FIXED_CASES = [
    {"npc": 0xF4, "quest": 1, "arg0": 0xA0, "arg1": 0xB0, "arg2": 0, "bit": 1, "pick": 0},
    {"npc": 0xF4, "quest": 1, "arg0": 0xA0, "arg1": 0xB0, "arg2": 0, "bit": 0, "pick": 1},
    {"npc": 0xF4, "quest": 1, "arg0": 0xA0, "arg1": 0xB0, "arg2": 0, "bit": 0, "pick": 0},
    {"npc": 0xF5, "quest": 1, "arg0": 0xA0, "arg1": 0xB0, "arg2": 0, "bit": 1, "pick": 1},
    {"npc": 0xF4, "quest": 1, "arg0": 0xA0, "arg1": 0xB0, "arg2": 0, "bit": 2, "pick": 0},
    {"npc": 0xF4, "quest": 1, "arg0": 0xA0, "arg1": 0xB0, "arg2": 0, "bit": 2, "pick": 0x100},
    {"npc": 0xF4, "quest": 1, "arg0": 0xC0, "arg1": 0xD0, "arg2": 9, "bit": 0, "pick": 0x80},
]


def make_case(rng):
    return {
        "npc": rng.choice([0xF4, 0xF4, 0xF4, 0xF5, 0]),
        "quest": rng.randrange(1 << 32),
        "arg0": rng.randrange(1 << 32),
        "arg1": rng.randrange(1 << 32),
        "arg2": rng.randrange(1 << 32),
        "bit": rng.choice([0, 1, 2]),
        "pick": rng.choice([0, 1, 0x100, 0x80]),
    }


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", default=os.environ.get("D2_GAME_EXE", ""))
    ap.add_argument("--count", type=int, default=30)
    ap.add_argument("--seed", type=int, default=558)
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
    machine.hook(BIT_TEST, on_bit, 3)
    machine.hook(PICK, on_pick, 1)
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
    print(f"PASS: cain_staff_alert ({len(cases)} cases, {len(MUTATIONS)} mutants)")


if __name__ == "__main__":
    main()
