# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0046c770 (critter_step_walk) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python critter_step_walk.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_0046c770

FUN_0046c770 (0x0046c770..0x0046c7cd, 94 bytes) is a critter's walk step
maker: EAX the target unit (or null), EDI the critter, two stack arguments
(ret 8). It builds a command record on the stack: +0 the unit type [unit]
or 6 when the unit is null, +4 the unit id [unit + 0xc] or -1 when null,
+8 zero, +0xc FUN_00648e30(critter +0x2c), +0x10 the second stack argument,
+0x14 the byte FUN_00648ea0(critter +0x2c) zero-extended. It then calls
FUN_004aff60(ECX the first stack argument, EDX the critter, the record).
The three callees are stubbed and recorded.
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

FUNC = 0x0046C770
PATH_TYPE = 0x00648E30
PATH_STEPS = 0x00648EA0
COMMAND = 0x004AFF60

STATE = {}
CALLS = []


def on_type(e):
    CALLS.append(("type", e.arg(0)))
    return STATE["ptype"]


def on_steps(e):
    CALLS.append(("steps", e.arg(0)))
    return STATE["steps"]


def on_command(e):
    rec = e.arg(0)
    fields = tuple(e.r32(rec + 4 * i) for i in range(6))
    CALLS.append(("command", e.mu.reg_read(UC_X86_REG_ECX), e.mu.reg_read(UC_X86_REG_EDX), fields))
    return STATE["cret"]


def setup(machine):
    machine.hook(PATH_TYPE, on_type, 1)
    machine.hook(PATH_STEPS, on_steps, 1)
    machine.hook(COMMAND, on_command, 1)


def run_case(machine, case):
    CALLS.clear()
    critter = machine.alloc(0x40)
    unit = machine.alloc(0x10)
    path = machine.alloc(0xA0)
    machine.w32(critter + 0x2C, path)
    machine.w32(unit, case["utype"])
    machine.w32(unit + 0xC, case["uid"])
    STATE["ptype"] = case["ptype"]
    STATE["steps"] = case["steps"]
    STATE["cret"] = case["cret"]
    eax = machine.call(FUNC, case["a0"], case["a1"], limit=LIMIT, require_return=True,
                       regs={"eax": 0 if case["null"] else unit, "edi": critter})
    case["_p"] = (critter, unit, path)
    return eax, list(CALLS)


def model(case, null_type=6, null_id=0xFFFFFFFF):
    critter, unit, path = case["_p"]
    t = null_type if case["null"] else case["utype"]
    i = null_id if case["null"] else case["uid"]
    rec = (t, i, 0, case["ptype"], case["a1"], case["steps"] & 0xFF)
    calls = [("type", path), ("steps", path), ("command", case["a0"], critter, rec)]
    return case["cret"], calls


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "null_type_5":
        return model(case, null_type=5)
    if name == "null_id_0":
        return model(case, null_id=0)
    if name == "steps_full":
        ret, calls = model(case)
        calls = list(calls)
        c = calls[-1]
        rec = c[3][:5] + (case["steps"],)
        calls[-1] = c[:3] + (rec,)
        return ret, calls
    if name == "args_swapped":
        return model(dict(case, a0=case["a1"], a1=case["a0"]))
    raise ValueError(name)


MUTATIONS = {
    "null_type_5": "null unit gives type 5",
    "null_id_0": "null unit gives id 0",
    "steps_full": "step byte not zero-extended",
    "args_swapped": "the second stack argument stored instead of passed on",
}

FIXED_CASES = [
    {"null": True, "utype": 1, "uid": 7, "ptype": 0xE, "steps": 0x1FF, "cret": 3, "a0": 0x11, "a1": 0x22},
    {"null": False, "utype": 1, "uid": 7, "ptype": 0xE, "steps": 0x4D, "cret": 4, "a0": 0x33, "a1": 0x44},
    {"null": False, "utype": 0, "uid": 0, "ptype": 0, "steps": 0xFFFFFF80, "cret": 0, "a0": 0, "a1": 0},
    {"null": True, "utype": 2, "uid": 9, "ptype": 5, "steps": 0x1234, "cret": 9, "a0": 5, "a1": 6},
]


def make_case(rng):
    return {"null": rng.randrange(3) == 0, "utype": rng.randrange(1 << 32), "uid": rng.randrange(1 << 32),
            "ptype": rng.randrange(1 << 32), "steps": rng.randrange(1 << 32), "cret": rng.randrange(1 << 32),
            "a0": rng.randrange(1 << 32), "a1": rng.randrange(1 << 32)}


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", default=os.environ.get("D2_GAME_EXE", ""))
    ap.add_argument("--count", type=int, default=30)
    ap.add_argument("--seed", type=int, default=618)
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
    print(f"PASS: critter_step_walk ({len(cases)} cases, {len(MUTATIONS)} mutants)")


if __name__ == "__main__":
    main()
