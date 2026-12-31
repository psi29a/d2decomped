# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_004e6f00 (lightning_mastery_bonus) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python lightning_mastery_bonus.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_004e6f00

FUN_004e6f00 (0x004e6f00..0x004e6f59, 90 bytes) adds the lightning mastery bonus to a
skill's damage range: EAX the skill record, the stack argument (ret 4) a
pointer to the low value, EBX a pointer to the high value. It does nothing
when the skill is null or its +0x1dc byte is not 2. Otherwise it reads
stat 0x14a of the local player (FUN_00463dd0) with FUN_00625480(player,
0x14a, 0); a zero stat changes nothing. Otherwise each value is increased
by FUN_00483360(value, stat, 100), the value times the stat divided by 100.
The player and stat lookups are stubbed and recorded;
FUN_00483360 runs.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
LIMIT = 4000

STATE = {}
CALLS = []


def on_player(e):
    CALLS.append(("player",))
    return STATE["player"]


def on_stat(e):
    CALLS.append(("stat", e.arg(0), e.arg(1), e.arg(2)))
    return 0 if e.arg(1) != STAT else STATE["stat"]


def signed(v):
    v &= 0xFFFFFFFF
    return v - (1 << 32) if v & 0x80000000 else v


def setup(machine):
    machine.hook(GET_PLAYER, on_player, 0)
    machine.hook(STAT_VALUE, on_stat, 3)


def run_case(machine, case):
    CALLS.clear()
    skill = machine.alloc(0x1E0)
    player = machine.alloc(0x10)
    low = machine.alloc(4)
    high = machine.alloc(4)
    machine.mu.mem_write(skill + 0x1DC, bytes([case["etype"]]))
    machine.w32(low, case["low"])
    machine.w32(high, case["high"])
    STATE["player"] = player
    STATE["stat"] = case["stat"]
    machine.call(FUNC, low, limit=LIMIT, require_return=True,
                 regs={"eax": 0 if case["null"] else skill, "ebx": high})
    case["_player"] = player
    return machine.r32(low), machine.r32(high), list(CALLS)


def low32(v):
    return signed(v & 0xFFFFFFFF)


def bonus(value, stat, divisor=100):
    """FUN_00483360(ECX value, EDX stat, stack divisor): signed, toward zero."""
    value, stat, divisor = signed(value), signed(stat), signed(divisor)
    if divisor == 0:
        return 0

    def tdiv(a, b):
        q = abs(a) // abs(b)
        return q if (a < 0) == (b < 0) else -q

    if value > 0x100000:
        if divisor > (value >> 4):
            return tdiv(value * stat, divisor)
        return low32(tdiv(value, divisor) * stat)
    if stat > 0x10000:
        if divisor <= (stat >> 4):
            return low32(tdiv(stat, divisor) * value)
        return tdiv(value * stat, divisor)
    return tdiv(low32(value * stat), divisor)


def model(case, want, stat_id, divisor=100):
    calls = [("player",)]
    low, high = case["low"], case["high"]
    if case["null"] or case["etype"] != want:
        return low, high, calls
    calls.append(("stat", STATE_PLAYER[0], stat_id, 0))
    if case["stat"] == 0:
        return low, high, calls
    low = (low + bonus(low, case["stat"], divisor)) & 0xFFFFFFFF
    high = (high + bonus(high, case["stat"], divisor)) & 0xFFFFFFFF
    return low, high, calls


STATE_PLAYER = [0]

FUNC = 0x004E6F00
GET_PLAYER = 0x00463DD0
STAT_VALUE = 0x00625480
PERCENT = 0x00483360
STAT = 0x14A
WANT = 2


def predict(case):
    STATE_PLAYER[0] = case["_player"]
    return model(case, WANT, STAT)


def mutated_predict(name, case):
    STATE_PLAYER[0] = case["_player"]
    if name == "etype_other":
        return model(case, 3 - WANT, STAT)
    if name == "stat_other":
        return model(case, WANT, STAT ^ 3)
    if name == "divisor_10":
        return model(case, WANT, STAT, divisor=10)
    if name == "high_kept":
        low, high, calls = model(case, WANT, STAT)
        return low, case["high"], calls
    raise ValueError(name)


MUTATIONS = {
    "etype_other": "the other mastery element accepted",
    "stat_other": "the other mastery stat read",
    "divisor_10": "the bonus divided by 10",
    "zero_stat_applied": "placeholder",
}
del MUTATIONS["zero_stat_applied"]

FIXED_CASES = [
    {"null": False, "etype": 2, "stat": 50, "low": 1000, "high": 2000},
    {"null": False, "etype": 2, "stat": 0, "low": 1000, "high": 2000},
    {"null": True, "etype": 2, "stat": 50, "low": 1000, "high": 2000},
    {"null": False, "etype": 1, "stat": 50, "low": 1000, "high": 2000},
    {"null": False, "etype": 0, "stat": 50, "low": 1000, "high": 2000},
    {"null": False, "etype": 2, "stat": 33, "low": 0xFFFFFFF6, "high": 7},
    {"null": False, "etype": 2, "stat": 0xFFFFFFCE, "low": 1000, "high": 0xFFFFFC18},
    {"null": False, "etype": 2, "stat": 0xFFFFFFFF, "low": 0x7FFFFFFF, "high": 0x80000000},
]


def make_case(rng):
    return {"null": rng.randrange(6) == 0, "etype": rng.choice([2, 2, 2, 1, 0, 4]),
            "stat": rng.choice([0, 1, 25, 50, 100, 0xFFFFFFCE, rng.randrange(1 << 32)]),
            "low": rng.choice([0, 7, 1000, 0xFFFFFFF6, rng.randrange(1 << 32)]),
            "high": rng.choice([0, 9, 2000, 0xFFFFFC18, rng.randrange(1 << 32)])}


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", default=os.environ.get("D2_GAME_EXE", ""))
    ap.add_argument("--count", type=int, default=30)
    ap.add_argument("--seed", type=int, default=608)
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
    print(f"PASS: lightning_mastery_bonus ({len(cases)} cases, {len(MUTATIONS)} mutants)")


if __name__ == "__main__":
    main()
