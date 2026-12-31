# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0046cdc0 (bat_critter_ai) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python bat_critter_ai.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_0046cdc0

FUN_0046cdc0 (0x0046cdc0..0x0046ce38, 121 bytes) is the bat's AI step: EAX
the bat, two stack words (ret 8), the player and the player's distance. It
does nothing unless the bat is non-null and a monster (type +0x10 == 1).
With the player 5 or more subtiles away it wanders with
FUN_0046c960(ESI bat, 9, 1, 0). Closer, it advances the bat's seed (+0x20 low,
+0x24 high: low * 0x6ac690c5 + high) and, when the new low modulo 100 is
below 66, flees with FUN_0046c7d0(EAX player, bat, 8, 1, 0x1e); otherwise it
wanders with FUN_0046c960(ESI bat, 0xc, 1, 0x1e). The callees are stubbed
and recorded.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_ESI

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
LIMIT = 4000
SEED = 683
NAME = "bat_critter_ai"

FUNC = 0x0046CDC0
FLEE = 0x0046C7D0
WANDER = 0x0046C960
MULT = 0x6AC690C5

STATE = {}
CALLS = []


def on_flee(e):
    CALLS.append(("flee", e.mu.reg_read(UC_X86_REG_EAX) == STATE["player"], e.arg(0) == STATE["bat"],
                  e.arg(1), e.arg(2), e.arg(3)))
    return 0


def on_wander(e):
    CALLS.append(("wander", e.mu.reg_read(UC_X86_REG_ESI) == STATE["bat"], e.arg(0), e.arg(1), e.arg(2)))
    return 0


def setup(machine):
    machine.hook(FLEE, on_flee, 4)
    machine.hook(WANDER, on_wander, 3)


def run_case(machine, case):
    CALLS.clear()
    bat = machine.alloc(0x40) if case["bat"] else 0
    player = machine.alloc(0x40)
    if bat:
        machine.w32(bat + 0x10, case["type"])
        machine.w32(bat + 0x20, case["low"])
        machine.w32(bat + 0x24, case["high"])
    STATE.update(bat=bat, player=player)
    machine.call(FUNC, player, case["dist"], limit=LIMIT, require_return=True, regs={"eax": bat})
    seed = (machine.r32(bat + 0x20), machine.r32(bat + 0x24)) if bat else None
    return seed, list(CALLS)


def step(low, high):
    product = low * MULT + high
    return product & 0xFFFFFFFF, (product >> 32) & 0xFFFFFFFF


def model(case, near=5, chance=66, monster=1):
    if not case["bat"] or case["type"] != monster:
        return ((case["low"], case["high"]) if case["bat"] else None), []
    if case["dist"] >= near:
        return (case["low"], case["high"]), [("wander", True, 9, 1, 0)]
    low, high = step(case["low"], case["high"])
    if low % 100 < chance:
        calls = [("flee", True, True, 8, 1, 0x1E)]
    else:
        calls = [("wander", True, 0xC, 1, 0x1E)]
    return (low, high), calls


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "near_4":
        return model(case, near=4)
    if name == "chance_67":
        return model(case, chance=67)
    if name == "type_0":
        return model(case, monster=0)
    if name == "flee_wander_swapped":
        seed, calls = model(case)
        swapped = []
        for c in calls:
            if c[0] == "flee":
                swapped.append(("wander", True, 0xC, 1, 0x1E))
            elif c[2] == 0xC:
                swapped.append(("flee", True, True, 8, 1, 0x1E))
            else:
                swapped.append(c)
        return seed, swapped
    raise ValueError(name)


MUTATIONS = {
    "near_4": "player counted near only under 4 subtiles",
    "chance_67": "flee threshold 67 instead of 66",
    "type_0": "units of type 0 treated as bats",
    "flee_wander_swapped": "flee and wander 12 exchanged",
}


def seed_for(rem, high=0):
    # find a low whose successor modulo 100 is rem
    for low in range(0, 100000):
        if step(low, high)[0] % 100 == rem:
            return low
    raise ValueError(rem)


FIXED_CASES = [
    {"bat": False, "type": 1, "low": 1, "high": 2, "dist": 0},
    {"bat": True, "type": 0, "low": 1, "high": 2, "dist": 0},
    {"bat": True, "type": 2, "low": 1, "high": 2, "dist": 0},
    {"bat": True, "type": 1, "low": 1, "high": 2, "dist": 5},
    {"bat": True, "type": 1, "low": 1, "high": 2, "dist": 4},
    {"bat": True, "type": 1, "low": seed_for(65), "high": 0, "dist": 0},
    {"bat": True, "type": 1, "low": seed_for(66), "high": 0, "dist": 1},
    {"bat": True, "type": 1, "low": seed_for(0), "high": 0xFFFFFFFF, "dist": 2},
    {"bat": True, "type": 1, "low": seed_for(99), "high": 5, "dist": 3},
    {"bat": True, "type": 1, "low": seed_for(65), "high": 0, "dist": 6},
]


def make_case(rng):
    return {"bat": rng.random() < 0.9, "type": rng.choice([1, 1, 1, 0, 2]),
            "low": rng.randrange(1 << 32), "high": rng.randrange(1 << 32), "dist": rng.randrange(0, 9)}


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
