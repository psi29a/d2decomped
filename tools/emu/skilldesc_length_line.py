# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_004edc40 (skilldesc_length_line) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python skilldesc_length_line.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_004edc40

FUN_004edc40 (0x004edc40..0x004edc9a, 91 bytes) writes a skill's cold or
poison length line. It calls FUN_00644f20(EDX, ECX, EAX, 0) and returns 0 when
that is null. Otherwise the byte at the second stack argument (ret 8) +0x1dc
selects the string: 4 gives 0x10a9, 5 gives 0x10aa, anything else returns 0.
It returns FUN_004edb30(the result, the string, 0) with EBX the first stack
argument. The callees are stubbed and recorded.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EBX

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
LIMIT = 4000

FUNC = 0x004EDC40
SKILL_RECORD = 0x00644F20
LENGTH_LINE = 0x004EDB30

STATE = {}
CALLS = []


def on_record(e):
    CALLS.append(("record", e.arg(0), e.arg(1), e.arg(2), e.arg(3)))
    return STATE["rec"]


def on_line(e):
    CALLS.append(("line", e.mu.reg_read(UC_X86_REG_ECX), e.mu.reg_read(UC_X86_REG_EBX),
                  e.arg(0), e.arg(1)))
    return STATE["ret"]


def setup(machine):
    machine.hook(SKILL_RECORD, on_record, 4)
    machine.hook(LENGTH_LINE, on_line, 2)


def run_case(machine, case):
    CALLS.clear()
    skill = machine.alloc(0x1E0)
    rec = machine.alloc(0x10)
    machine.mu.mem_write(skill + 0x1DC, bytes([case["etype"]]))
    STATE["rec"] = 0 if case["null"] else rec
    STATE["ret"] = case["ret"]
    eax = machine.call(FUNC, case["out"], skill, ecx=case["ecx"], edx=case["edx"],
                       limit=LIMIT, require_return=True, regs={"eax": case["eax"]})
    run = (rec, eax, list(CALLS))
    case["_run"] = run
    return eax, list(CALLS)


def model(case, rec, cold=4, poison=5, cold_id=0x10A9, poison_id=0x10AA):
    calls = [("record", case["edx"], case["ecx"], case["eax"], 0)]
    if case["null"]:
        return 0, calls
    if case["etype"] == cold:
        sid = cold_id
    elif case["etype"] == poison:
        sid = poison_id
    else:
        return 0, calls
    calls.append(("line", rec, case["out"], sid, 0))
    return case["ret"], calls


def predict(case):
    return model(case, case["_run"][0])


def mutated_predict(name, case):
    rec = case["_run"][0]
    if name == "cold_3":
        return model(case, rec, cold=3)
    if name == "ids_swapped":
        return model(case, rec, cold_id=0x10AA, poison_id=0x10A9)
    if name == "returns_zero":
        ret, calls = model(case, rec)
        return 0, calls
    if name == "poison_6":
        return model(case, rec, poison=6)
    raise ValueError(name)


MUTATIONS = {
    "cold_3": "element 3 treated as cold",
    "ids_swapped": "the cold and poison string ids swapped",
    "returns_zero": "FUN_004edb30's result not returned",
    "poison_6": "element 6 treated as poison",
}

FIXED_CASES = [
    {"etype": 4, "null": False, "ret": 0x55, "out": 0x100, "ecx": 1, "edx": 2, "eax": 3},
    {"etype": 5, "null": False, "ret": 0x66, "out": 0x200, "ecx": 4, "edx": 5, "eax": 6},
    {"etype": 3, "null": False, "ret": 0x77, "out": 0x300, "ecx": 7, "edx": 8, "eax": 9},
    {"etype": 6, "null": False, "ret": 0x77, "out": 0x300, "ecx": 7, "edx": 8, "eax": 9},
    {"etype": 4, "null": True, "ret": 0x88, "out": 0x400, "ecx": 7, "edx": 8, "eax": 9},
    {"etype": 0, "null": False, "ret": 0, "out": 0, "ecx": 0, "edx": 0, "eax": 0},
]


def make_case(rng):
    return {"etype": rng.choice([0, 1, 2, 3, 4, 4, 5, 5, 6]), "null": rng.randrange(5) == 0,
            "ret": rng.randrange(1 << 32), "out": rng.randrange(1 << 32),
            "ecx": rng.randrange(1 << 32), "edx": rng.randrange(1 << 32), "eax": rng.randrange(1 << 32)}


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", default=os.environ.get("D2_GAME_EXE", ""))
    ap.add_argument("--count", type=int, default=30)
    ap.add_argument("--seed", type=int, default=609)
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
        case["_actual"] = actual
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
    print(f"PASS: skilldesc_length_line ({len(cases)} cases, {len(MUTATIONS)} mutants)")


if __name__ == "__main__":
    main()
