# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_005dcc60 (ai_sight_candidate) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python ai_sight_candidate.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_005dcc60

FUN_005dcc60 (0x005dcc60..0x005dccbe, 95 bytes) considers one foe as a
sight candidate: ECX passed on, EDX the looking unit, stack arguments the
candidate and the best record (ret 8), and returns 0. It skips the candidate
when it is the record's own unit (+8), or when FUN_005dc970 (EDI the looking
unit, ESI the candidate, the ECX argument on the stack) returns 0. The
distance is FUN_005dc380(candidate, looking unit); the candidate is skipped
when it is above 0x30, when FUN_005dc920(candidate) is at most 1, when the
distance is not below the best distance (+4), or when FUN_00622aa0(candidate,
looking unit, 4) is nonzero (all signed). Otherwise the record takes the
candidate at +0 and the distance at +4. The callees are stubbed.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EDI, UC_X86_REG_ESI

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
LIMIT = 4000

FUNC = 0x005DCC60
IS_ENEMY = 0x005DC970
DISTANCE = 0x005DC380
THREAT = 0x005DC920
LINE = 0x00622AA0

STATE = {}
CALLS = []


def on_enemy(e):
    CALLS.append(("enemy", e.mu.reg_read(UC_X86_REG_EDI), e.mu.reg_read(UC_X86_REG_ESI), e.arg(0)))
    return STATE["enemy"]


def on_distance(e):
    CALLS.append(("distance", e.mu.reg_read(UC_X86_REG_ECX), e.mu.reg_read(UC_X86_REG_EDX)))
    return STATE["dist"] & 0xFFFFFFFF


def on_threat(e):
    CALLS.append(("threat", e.mu.reg_read(UC_X86_REG_ECX)))
    return STATE["threat"] & 0xFFFFFFFF


def on_line(e):
    CALLS.append(("line", e.arg(0), e.arg(1), e.arg(2)))
    return STATE["line"]


def setup(machine):
    machine.hook(IS_ENEMY, on_enemy, 1)
    machine.hook(DISTANCE, on_distance, 0)
    machine.hook(THREAT, on_threat, 0)
    machine.hook(LINE, on_line, 3)


def run_case(machine, case):
    CALLS.clear()
    cand = machine.alloc(0x10)
    look = machine.alloc(0x10)
    rec = machine.alloc(0x10)
    own = cand if case["own"] else machine.alloc(0x10)
    machine.w32(rec, case["best_unit"])
    machine.w32(rec + 4, case["best"] & 0xFFFFFFFF)
    machine.w32(rec + 8, own)
    for k in ("enemy", "dist", "threat", "line"):
        STATE[k] = case[k]
    eax = machine.call(FUNC, cand, rec, ecx=case["ecx"], edx=look, limit=LIMIT, require_return=True)
    case["_p"] = (cand, look)
    return eax, machine.r32(rec), machine.s32(rec + 4), list(CALLS)


def signed(v):
    v &= 0xFFFFFFFF
    return v - (1 << 32) if v & 0x80000000 else v


def model(case, max_dist=0x30, mask=4):
    cand, look = case["_p"]
    calls = []
    best_unit, best = case["best_unit"], signed(case["best"])
    if not case["own"]:
        calls.append(("enemy", look, cand, case["ecx"]))
        if case["enemy"] != 0:
            calls.append(("distance", cand, look))
            dist = signed(case["dist"])
            if dist <= max_dist:
                calls.append(("threat", cand))
                if signed(case["threat"]) > 1:
                    if dist < best:
                        calls.append(("line", cand, look, mask))
                        if case["line"] == 0:
                            best_unit, best = cand, dist
    return 0, best_unit, best, calls


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "max_31":
        return model(case, max_dist=0x31)
    if name == "mask_5":
        return model(case, mask=5)
    if name == "threat_ge_1":
        cand, look = case["_p"]
        base = model(case)
        if signed(case["threat"]) == 1 and not case["own"] and case["enemy"] != 0 and signed(case["dist"]) <= 0x30:
            c = dict(case, threat=2)
            return model(c)
        return base
    if name == "best_inclusive":
        res = model(case)
        cand, look = case["_p"]
        dist = signed(case["dist"])
        if (not case["own"] and case["enemy"] and dist <= 0x30 and signed(case["threat"]) > 1
                and dist == signed(case["best"]) and case["line"] == 0):
            calls = res[3] + [("line", cand, look, 4)]
            return 0, cand, dist, calls
        return res
    raise ValueError(name)


MUTATIONS = {
    "max_31": "distance limit 0x31",
    "mask_5": "line test with mask 5",
    "threat_ge_1": "threat 1 accepted",
    "best_inclusive": "distance equal to the best accepted",
}

FIXED_CASES = [
    {"own": False, "enemy": 1, "dist": 0x30, "threat": 2, "line": 0, "best": 0x40, "best_unit": 0x10, "ecx": 5},
    {"own": False, "enemy": 1, "dist": 0x31, "threat": 2, "line": 0, "best": 0x40, "best_unit": 0x10, "ecx": 5},
    {"own": False, "enemy": 1, "dist": 5, "threat": 1, "line": 0, "best": 0x40, "best_unit": 0x10, "ecx": 6},
    {"own": False, "enemy": 1, "dist": 5, "threat": 2, "line": 0, "best": 5, "best_unit": 0x10, "ecx": 6},
    {"own": True, "enemy": 1, "dist": 5, "threat": 2, "line": 0, "best": 0x40, "best_unit": 0x10, "ecx": 6},
    {"own": False, "enemy": 0, "dist": 5, "threat": 2, "line": 0, "best": 0x40, "best_unit": 0x10, "ecx": 6},
    {"own": False, "enemy": 1, "dist": 5, "threat": 2, "line": 1, "best": 0x40, "best_unit": 0x10, "ecx": 6},
    {"own": False, "enemy": 1, "dist": -3, "threat": -1, "line": 0, "best": 0x40, "best_unit": 0x10, "ecx": 6},
]


def make_case(rng):
    return {"own": rng.randrange(6) == 0, "enemy": rng.choice([0, 1, 1, 1]),
            "dist": rng.choice([rng.randrange(-5, 0x40), rng.randrange(1 << 32) - (1 << 31)]),
            "threat": rng.choice([-1, 0, 1, 2, 3]), "line": rng.choice([0, 0, 1]),
            "best": rng.randrange(-5, 0x40), "best_unit": rng.randrange(1 << 32), "ecx": rng.randrange(1 << 32)}


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", default=os.environ.get("D2_GAME_EXE", ""))
    ap.add_argument("--count", type=int, default=30)
    ap.add_argument("--seed", type=int, default=623)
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
    print(f"PASS: ai_sight_candidate ({len(cases)} cases, {len(MUTATIONS)} mutants)")


if __name__ == "__main__":
    main()
