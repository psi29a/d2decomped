# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_005b65d0 (hephasto_hammer_drop) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python hephasto_hammer_drop.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_005b65d0

FUN_005b65d0 (0x005b65d0..0x005b660f, 64 bytes) is fastcall: ECX the quest
record, EDX an event. When the record's +9 byte is 0 it returns. Otherwise
it writes the item code 0x20686668 ("hfh ") at event +8's +0xb8 and calls
FUN_00559a30 with ECX = event +0, EDX = event +8 and stack arguments
7, &local, 0, -1, 0. When that returns nonzero it increments the dword at
record data (+0x18) +0x10. The callee is stubbed and recorded.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x005B65D0
DROP = 0x00559A30
LIMIT = 2000
CODE = 0x20686668

STATE = {}
CALLS = []


def on_drop(e):
    item = e.mu.reg_read(UC_X86_REG_EDX)
    CALLS.append(("drop", e.mu.reg_read(UC_X86_REG_ECX), item, e.arg(0), e.arg(2), e.arg(3), e.arg(4),
                  e.r32(item + 0xB8)))
    return STATE["ret"]


def run_case(machine, case):
    CALLS.clear()
    STATE["ret"] = case["ret"]
    data = machine.alloc(0x20)
    rec = machine.alloc(0x20)
    ev = machine.alloc(0x10)
    item = machine.alloc(0xC0)
    machine.w32(rec + 0x18, data)
    machine.mu.mem_write(rec + 9, bytes([case["active"]]))
    machine.w32(data + 0x10, case["counter"])
    machine.w32(ev, case["owner"])
    machine.w32(ev + 8, item)
    machine.w32(item + 0xB8, 0x11111111)
    machine.call(FUNC, ecx=rec, edx=ev, limit=LIMIT, require_return=True)
    return ev, item, machine.r32(item + 0xB8), machine.r32(data + 0x10), list(CALLS)


def model(case, ev, item, code=CODE, step=1, zero_skips=True):
    if zero_skips and case["active"] == 0:
        return 0x11111111, case["counter"], []
    calls = [("drop", case["owner"], item, 7, 0, 0xFFFFFFFF, 0, code)]
    counter = case["counter"]
    if case["ret"] != 0:
        counter = (counter + step) & 0xFFFFFFFF
    return code, counter, calls


def predict(case):
    ev, item, _, _, _ = case["_run"]
    return model(case, ev, item)


def mutated_predict(name, case):
    ev, item, _, _, _ = case["_run"]
    if name == "code_hfhx":
        return model(case, ev, item, code=0x78686668)
    if name == "step_2":
        return model(case, ev, item, step=2)
    if name == "inactive_runs":
        return model(case, ev, item, zero_skips=False)
    if name == "count_on_fail":
        code, counter, calls = model(case, ev, item)
        if calls and case["ret"] == 0:
            counter = (case["counter"] + 1) & 0xFFFFFFFF
        return code, counter, calls
    raise ValueError(name)


MUTATIONS = {
    "code_hfhx": "item code written as hfhx",
    "step_2": "counter incremented by 2",
    "inactive_runs": "a record whose +9 byte is 0 still drops",
    "count_on_fail": "counter incremented even when the drop returns 0",
}

FIXED_CASES = [
    {"active": 1, "ret": 1, "counter": 4, "owner": 0x7000},
    {"active": 1, "ret": 0, "counter": 4, "owner": 0x7000},
    {"active": 0, "ret": 1, "counter": 4, "owner": 0x7000},
    {"active": 2, "ret": 5, "counter": 0xFFFFFFFF, "owner": 0x8000},
]


def make_case(rng):
    return {"active": rng.choice([0, 1, 1, 2]), "ret": rng.choice([0, 1, 7]),
            "counter": rng.randrange(1 << 32), "owner": rng.randrange(1 << 32)}


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", default=os.environ.get("D2_GAME_EXE", ""))
    ap.add_argument("--count", type=int, default=30)
    ap.add_argument("--seed", type=int, default=559)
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
    machine.hook(DROP, on_drop, 5)
    results = []
    fails = []
    for idx, case in enumerate(cases):
        run = run_case(machine, case)
        case["_run"] = run
        actual = (run[2], run[3], run[4])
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
    print(f"PASS: hephasto_hammer_drop ({len(cases)} cases, {len(MUTATIONS)} mutants)")


if __name__ == "__main__":
    main()
