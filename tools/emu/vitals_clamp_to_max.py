# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0056b6c0 (vitals_clamp_to_max) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python vitals_clamp_to_max.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_0056b6c0

FUN_0056b6c0 (0x0056b6c0..0x0056b739, 122 bytes) cuts a unit's vitals to
their maxima, ECX the unit. For life (stat 6, maximum FUN_00625d10), mana
(stat 8, maximum FUN_00625d60) and stamina (stat 0xa, maximum
FUN_00625db0) it reads the stat with FUN_00625480(unit, stat, 0) and, when
that is above the maximum (signed), sets it to the maximum with
FUN_00627260(unit, stat, maximum, 0). It ends with the animation rate
refresh FUN_00623f50(unit, 0x6dab88, 0x10b). The callees are stubbed and
recorded.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
LIMIT = 4000
SEED = 685
NAME = "vitals_clamp_to_max"

FUNC = 0x0056B6C0
MAX_LIFE = 0x00625D10
MAX_MANA = 0x00625D60
MAX_STAMINA = 0x00625DB0
GET_STAT = 0x00625480
SET_STAT = 0x00627260
REFRESH = 0x00623F50

STATE = {}
CALLS = []


def on_max_life(e):
    CALLS.append(("max", 6, e.arg(0) == STATE["unit"]))
    return STATE["max"][6]


def on_max_mana(e):
    CALLS.append(("max", 8, e.arg(0) == STATE["unit"]))
    return STATE["max"][8]


def on_max_stamina(e):
    CALLS.append(("max", 10, e.arg(0) == STATE["unit"]))
    return STATE["max"][10]


def on_get(e):
    CALLS.append(("get", e.arg(1), e.arg(0) == STATE["unit"], e.arg(2)))
    return STATE["cur"][e.arg(1)]


def on_set(e):
    CALLS.append(("set", e.arg(1), e.arg(2), e.arg(0) == STATE["unit"], e.arg(3)))
    return 0


def on_refresh(e):
    CALLS.append(("refresh", e.arg(0) == STATE["unit"], e.arg(1), e.arg(2)))
    return 0


def setup(machine):
    machine.hook(MAX_LIFE, on_max_life, 1)
    machine.hook(MAX_MANA, on_max_mana, 1)
    machine.hook(MAX_STAMINA, on_max_stamina, 1)
    machine.hook(GET_STAT, on_get, 3)
    machine.hook(SET_STAT, on_set, 4)
    machine.hook(REFRESH, on_refresh, 3)


def run_case(machine, case):
    CALLS.clear()
    unit = machine.alloc(0x40)
    STATE.update(unit=unit, max={int(k): v for k, v in case["max"].items()},
                 cur={int(k): v for k, v in case["cur"].items()})
    machine.call(FUNC, ecx=unit, limit=LIMIT, require_return=True)
    return list(CALLS)


def s32(v):
    v &= 0xFFFFFFFF
    return v - (1 << 32) if v & 0x80000000 else v


def model(case, stats=(6, 8, 10), equal_cuts=False, refresh=True):
    calls = []
    for stat in stats:
        calls.append(("max", stat, True))
        calls.append(("get", stat, True, 0))
        key = str(stat) if str(stat) in case["cur"] else "10"
        cur, top = s32(case["cur"][key]), s32(case["max"][key])
        if cur > top or (equal_cuts and cur == top):
            calls.append(("set", stat, case["max"][str(stat)], True, 0))
    if refresh:
        calls.append(("refresh", True, 0x6DAB88, 0x10B))
    return calls


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "stamina_stat_9":
        return model(case, stats=(6, 8, 9))
    if name == "equal_cuts":
        return model(case, equal_cuts=True)
    if name == "no_refresh":
        return model(case, refresh=False)
    if name == "unsigned_compare":
        calls = []
        for stat in (6, 8, 10):
            calls.append(("max", stat, True))
            calls.append(("get", stat, True, 0))
            if case["cur"][str(stat)] > case["max"][str(stat)]:  # stats 6, 8, 10 only
                calls.append(("set", stat, case["max"][str(stat)], True, 0))
        calls.append(("refresh", True, 0x6DAB88, 0x10B))
        return calls
    raise ValueError(name)


MUTATIONS = {
    "stamina_stat_9": "stat 9 clamped instead of stamina (10)",
    "equal_cuts": "a stat equal to its maximum set again",
    "no_refresh": "animation rate refresh skipped",
    "unsigned_compare": "stat and maximum compared as unsigned",
}

FIXED_CASES = [
    {"max": {"6": 100, "8": 100, "10": 100}, "cur": {"6": 100, "8": 100, "10": 100}},
    {"max": {"6": 100, "8": 100, "10": 100}, "cur": {"6": 101, "8": 99, "10": 100}},
    {"max": {"6": 100, "8": 100, "10": 100}, "cur": {"6": 99, "8": 101, "10": 101}},
    {"max": {"6": 0xFFFFFFFF, "8": 5, "10": 5}, "cur": {"6": 1, "8": 0xFFFFFFFF, "10": 0x80000000}},
    {"max": {"6": 5, "8": 0xFFFFFFFF, "10": 0x7FFFFFFF}, "cur": {"6": 0x80000000, "8": 0, "10": 0x80000000}},
    {"max": {"6": 0, "8": 0, "10": 0}, "cur": {"6": 0, "8": 1, "10": 0xFFFFFFFF}},
]


def make_case(rng):
    def pick():
        return rng.choice([rng.randrange(0, 200), rng.randrange(1 << 32)])
    mx = {str(s): pick() for s in (6, 8, 10)}
    cur = {str(s): rng.choice([mx[str(s)], pick()]) for s in (6, 8, 10)}
    return {"max": mx, "cur": cur}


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
