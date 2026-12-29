# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00588dd0 (a5q2_prisoner_cry) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python a5q2_prisoner_cry.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_00588dd0

FUN_00588dd0 (0x00588dd0..0x00588e0f, 64 bytes) takes ECX (the game) and
one stack argument (ret 4). It looks up quest record 0x20 with
FUN_00543640. It does nothing when the record is null, its +9 byte is 0,
its +0xb byte is 5, or the signed dword at data (+0x18) +0xa8 is >= 5.
Otherwise it sets the record's +0x14 byte to 0 and calls FUN_00544300 with
ECX the record, EDX 5 and stack arguments 0, 0x5879d0, 1. The callees are
stubbed and recorded.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x00588DD0
GET_QUEST = 0x00543640
SET_LOG = 0x00544300
LIMIT = 2000

STATE = {}
CALLS = []


def on_get(e):
    CALLS.append(("get", e.mu.reg_read(UC_X86_REG_EDX)))
    return STATE["rec"]


def on_set(e):
    rec = e.mu.reg_read(UC_X86_REG_ECX)
    CALLS.append(("set", rec, e.mu.reg_read(UC_X86_REG_EDX), e.arg(0), e.arg(1), e.arg(2),
                  e.read(rec + 0x14, 1)[0]))
    return 0


def run_case(machine, case):
    CALLS.clear()
    data = machine.alloc(0x100)
    rec = machine.alloc(0x20)
    machine.w32(data + 0xA8, case["count"] & 0xFFFFFFFF)
    machine.w32(rec + 0x18, data)
    machine.mu.mem_write(rec + 9, bytes([case["active"]]))
    machine.mu.mem_write(rec + 0x0B, bytes([case["log"]]))
    machine.mu.mem_write(rec + 0x14, b"\x77")
    STATE["rec"] = 0 if case["null"] else rec
    machine.call(FUNC, 0, ecx=case["game"], limit=LIMIT, require_return=True)
    return rec, list(CALLS)


def signed(v):
    v &= 0xFFFFFFFF
    return v - (1 << 32) if v & 0x80000000 else v


def model(case, rec, quest=0x20, limit=5, log_value=5, skip_log_check=False, written=0):
    calls = [("get", quest)]
    if case["null"] or case["active"] == 0:
        return calls
    if not skip_log_check and case["log"] == 5:
        return calls
    if signed(case["count"]) >= limit:
        return calls
    calls.append(("set", rec, log_value, 0, 0x005879D0, 1, written))
    return calls


def predict(case):
    rec, _ = case["_run"]
    return model(case, rec)


def mutated_predict(name, case):
    rec, _ = case["_run"]
    if name == "quest_21":
        return model(case, rec, quest=0x21)
    if name == "limit_6":
        return model(case, rec, limit=6)
    if name == "log_4":
        return model(case, rec, log_value=4)
    if name == "log_check_skipped":
        return model(case, rec, skip_log_check=True)
    if name == "byte_kept":
        return model(case, rec, written=0x77)
    raise ValueError(name)


MUTATIONS = {
    "quest_21": "quest record 0x21 looked up",
    "limit_6": "the +0xa8 limit 6 instead of 5",
    "log_4": "FUN_00544300 called with 4 instead of 5",
    "log_check_skipped": "a record whose +0xb is 5 still logged",
    "byte_kept": "the +0x14 byte not cleared",
}

FIXED_CASES = [
    {"null": False, "active": 1, "log": 0, "count": 0, "game": 0x1000},
    {"null": True, "active": 1, "log": 0, "count": 0, "game": 0x1000},
    {"null": False, "active": 0, "log": 0, "count": 0, "game": 0x1000},
    {"null": False, "active": 1, "log": 5, "count": 0, "game": 0x1000},
    {"null": False, "active": 1, "log": 4, "count": 4, "game": 0x1000},
    {"null": False, "active": 1, "log": 0, "count": 5, "game": 0x1000},
    {"null": False, "active": 1, "log": 0, "count": 6, "game": 0x1000},
    {"null": False, "active": 1, "log": 0, "count": 0xFFFFFFFF, "game": 0x1000},
    {"null": False, "active": 2, "log": 6, "count": 0x80000000, "game": 0x1000},
]


def make_case(rng):
    return {
        "null": rng.randrange(6) == 0,
        "active": rng.choice([0, 1, 1, 2]),
        "log": rng.choice([0, 4, 5, 5, 6]),
        "count": rng.choice([0, 3, 4, 5, 6, 0xFFFFFFFF, rng.randrange(1 << 32)]),
        "game": rng.randrange(1 << 32),
    }


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", default=os.environ.get("D2_GAME_EXE", ""))
    ap.add_argument("--count", type=int, default=30)
    ap.add_argument("--seed", type=int, default=557)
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
    machine.hook(GET_QUEST, on_get, 0)
    machine.hook(SET_LOG, on_set, 3)
    results = []
    fails = []
    for idx, case in enumerate(cases):
        rec, calls = run_case(machine, case)
        case["_run"] = (rec, calls)
        actual = calls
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
    print(f"PASS: a5q2_prisoner_cry ({len(cases)} cases, {len(MUTATIONS)} mutants)")


if __name__ == "__main__":
    main()
