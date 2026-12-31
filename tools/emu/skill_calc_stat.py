# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00643770 (skill_calc_stat) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python skill_calc_stat.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_00643770

FUN_00643770 (0x00643770..0x006437d1, 98 bytes) reads a stat for a skill calc:
ECX the stat id, EDX the suffix, the second stack argument a pointer to the
unit pointer (ret 8). It returns 0 when that pointer or the unit is null,
when the id is negative, or when the id is not below the ItemStatCost row
count at [0x744304] + 0xbd4 (signed). Stat 0x13 returns FUN_00622560(unit),
the attack rating. Otherwise suffix 1 returns FUN_006253b0(unit, id, 0),
suffix 2 returns FUN_00625500(unit, id, 0), and any other suffix returns
FUN_00625480(unit, id, 0). The callees are stubbed and recorded.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
LIMIT = 4000

FUNC = 6567792
ATTACK_RATING = 0x00622560
BASE_STAT = 0x006253B0
STAT_2 = 0x00625500
STAT_OTHER = 0x00625480
DATA = 0x00744304

STATE = {}
CALLS = []


def on_ar(e):
    CALLS.append(("ar", e.arg(0)))
    return STATE["ret"]


def make_stat(tag):
    def on_stat(e):
        CALLS.append((tag, e.arg(0), e.arg(1), e.arg(2)))
        return STATE["ret"]
    return on_stat


def setup(machine):
    machine.hook(ATTACK_RATING, on_ar, 1)
    machine.hook(BASE_STAT, make_stat("base"), 3)
    machine.hook(STAT_2, make_stat("s2"), 3)
    machine.hook(STAT_OTHER, make_stat("other"), 3)


def run_case(machine, case):
    CALLS.clear()
    holder = machine.alloc(0x10)
    unit = machine.alloc(0x10)
    data = machine.alloc(0xC00)
    machine.w32(holder, 0 if case["unull"] else unit)
    machine.w32(DATA, data)
    machine.w32(data + 0xBD4, case["count"])
    STATE["ret"] = case["ret"]
    eax = machine.call(FUNC, case["a0"], 0 if case["hnull"] else holder, ecx=case["sid"] & 0xFFFFFFFF,
                       edx=case["suffix"] & 0xFFFFFFFF, limit=LIMIT, require_return=True)
    case["_unit"] = unit
    return eax, list(CALLS)


def signed(v):
    v &= 0xFFFFFFFF
    return v - (1 << 32) if v & 0x80000000 else v


def model(case, ar=0x13):
    unit = case["_unit"]
    sid = signed(case["sid"])
    if case["hnull"] or case["unull"] or sid < 0 or sid >= signed(case["count"]):
        return 0, []
    if sid == ar:
        return case["ret"], [("ar", unit)]
    suffix = case["suffix"] & 0xFFFFFFFF
    tag = "base" if suffix == 1 else ("s2" if suffix == 2 else "other")
    return case["ret"], [(tag, unit, sid, 0)]


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "ar_14":
        return model(case, ar=0x14)
    if name == "suffix_swapped":
        ret, calls = model(case)
        calls = [({"base": "s2", "s2": "base"}.get(c[0], c[0]),) + c[1:] for c in calls]
        return ret, calls
    if name == "returns_zero":
        ret, calls = model(case)
        return 0, calls
    if name == "count_inclusive":
        sid = signed(case["sid"])
        if sid >= 0 and sid == signed(case["count"]) and not case["hnull"] and not case["unull"]:
            return model(dict(case, count=sid + 1))
        return model(case)
    raise ValueError(name)


MUTATIONS = {
    "ar_14": "stat 0x14 treated as attack rating",
    "suffix_swapped": "suffixes 1 and 2 swapped",
    "returns_zero": "callee result not returned",
    "count_inclusive": "stat id equal to the count accepted",
}

FIXED_CASES = [
    {"hnull": False, "unull": False, "sid": 0x13, "suffix": 1, "count": 0x100, "ret": 0x55, "a0": 1},
    {"hnull": False, "unull": False, "sid": 0x14, "suffix": 1, "count": 0x100, "ret": 0x56, "a0": 1},
    {"hnull": False, "unull": False, "sid": 0x14, "suffix": 2, "count": 0x100, "ret": 0x57, "a0": 1},
    {"hnull": False, "unull": False, "sid": 0x14, "suffix": 3, "count": 0x100, "ret": 0x58, "a0": 1},
    {"hnull": False, "unull": False, "sid": 0x14, "suffix": 0, "count": 0x100, "ret": 0x59, "a0": 1},
    {"hnull": False, "unull": False, "sid": 0x100, "suffix": 1, "count": 0x100, "ret": 0x5A, "a0": 1},
    {"hnull": False, "unull": False, "sid": -1, "suffix": 1, "count": 0x100, "ret": 0x5B, "a0": 1},
    {"hnull": True, "unull": False, "sid": 5, "suffix": 1, "count": 0x100, "ret": 0x5C, "a0": 1},
    {"hnull": False, "unull": True, "sid": 5, "suffix": 1, "count": 0x100, "ret": 0x5D, "a0": 1},
]


def make_case(rng):
    return {"hnull": rng.randrange(8) == 0, "unull": rng.randrange(8) == 0,
            "sid": rng.choice([0x13, 0x14, rng.randrange(-2, 0x30), -1]),
            "suffix": rng.choice([0, 1, 2, 3, 0xFFFFFFFF]), "count": rng.choice([0x20, 0x100, rng.randrange(0x30)]),
            "ret": rng.randrange(1, 1 << 32), "a0": rng.randrange(1 << 32)}


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", default=os.environ.get("D2_GAME_EXE", ""))
    ap.add_argument("--count", type=int, default=30)
    ap.add_argument("--seed", type=int, default=629)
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
    print(f"PASS: skill_calc_stat ({len(cases)} cases, {len(MUTATIONS)} mutants)")


if __name__ == "__main__":
    main()
