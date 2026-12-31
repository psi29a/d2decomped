# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0046c660 (critter_corpse_pick) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python critter_corpse_pick.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_0046c660

FUN_0046c660 (0x0046c660..0x0046c6dd, 126 bytes) offers a unit as a corpse
to a critter: fastcall critter ECX, candidate EDX, two stack words (ret 8),
pointers to the chosen unit and its distance. It answers 0. A candidate
must be a player (type 0) in mode 0 or 0x11, or a monster (type 1) in mode
0 or 0xc. Its distance to the critter (FUN_006416d0) must be 3..25, its
distance to the local player (FUN_00463dd0) over 7, and
FUN_0045c390(critter +0x20, 2) must be non-zero. Then *distance = the
critter distance and *unit = the candidate.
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
SEED = 692
NAME = "critter_corpse_pick"

FUNC = 0x0046C660
DISTANCE = 0x006416D0
LOCAL_PLAYER = 0x00463DD0
ROLL = 0x0045C390

STATE = {}
CALLS = []


def on_distance(e):
    a, b = e.arg(0), e.arg(1)
    if a == STATE["critter"] and b == STATE["cand"]:
        CALLS.append(("dist_critter",))
        return STATE["d_critter"]
    if a == STATE["cand"] and b == STATE["local"]:
        CALLS.append(("dist_local",))
        return STATE["d_local"]
    CALLS.append(("dist_other", a == STATE["critter"], b == STATE["cand"]))
    return 0


def on_local(e):
    CALLS.append(("local",))
    return STATE["local"]


def on_roll(e):
    CALLS.append(("roll", e.mu.reg_read(UC_X86_REG_ECX) == STATE["critter"] + 0x20,
                  e.mu.reg_read(UC_X86_REG_EDX)))
    return STATE["roll"]


def setup(machine):
    machine.hook(DISTANCE, on_distance, 2)
    machine.hook(LOCAL_PLAYER, on_local, 0)
    machine.hook(ROLL, on_roll, 0)


def run_case(machine, case):
    CALLS.clear()
    critter = machine.alloc(0x40)
    cand = machine.alloc(0x40) if case["cand"] else 0
    local = machine.alloc(0x40)
    out_unit = machine.alloc(4)
    out_dist = machine.alloc(4)
    machine.w32(out_unit, 0xEEEEEEEE)
    machine.w32(out_dist, 0xEEEEEEEE)
    if cand:
        machine.w32(cand, case["type"])
        machine.w32(cand + 0x10, case["mode"])
    STATE.update(critter=critter, cand=cand, local=local, d_critter=case["d_critter"],
                 d_local=case["d_local"], roll=case["roll"])
    answer = machine.call(FUNC, out_unit, out_dist, ecx=critter, edx=cand, limit=LIMIT,
                          require_return=True)
    unit = machine.r32(out_unit)
    label = "candidate" if cand != 0 and unit == cand else unit
    return (answer, label, machine.r32(out_dist)), list(CALLS)


def eligible(case, player_dead=(0, 0x11), monster_dead=(0, 0xC)):
    if not case["cand"]:
        return False
    if case["type"] == 0:
        return case["mode"] in player_dead
    if case["type"] == 1:
        return case["mode"] in monster_dead
    return False


def model(case, low=3, high=25, far=7, **kw):
    calls = []
    keep = (0, 0xEEEEEEEE, 0xEEEEEEEE)
    if not eligible(case, **kw):
        return keep, calls
    calls.append(("dist_critter",))
    d = case["d_critter"]
    if not low <= d <= high:
        return keep, calls
    calls.append(("local",))
    calls.append(("dist_local",))
    if case["d_local"] <= far:
        return keep, calls
    calls.append(("roll", True, 2))
    if case["roll"] == 0:
        return keep, calls
    return (0, "candidate", d), calls


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "low_2":
        return model(case, low=2)
    if name == "high_26":
        return model(case, high=26)
    if name == "far_6":
        return model(case, far=6)
    if name == "monster_dead_0x11":
        return model(case, monster_dead=(0, 0x11))
    raise ValueError(name)


MUTATIONS = {
    "low_2": "distance 2 from the critter accepted",
    "high_26": "distance 26 from the critter accepted",
    "far_6": "distance 7 from the local player accepted",
    "monster_dead_0x11": "monster mode 0x11 treated as dead",
}

FIXED_CASES = [
    {"cand": False, "type": 0, "mode": 0, "d_critter": 5, "d_local": 9, "roll": 1},
    {"cand": True, "type": 2, "mode": 0, "d_critter": 5, "d_local": 9, "roll": 1},
    {"cand": True, "type": 0, "mode": 0, "d_critter": 5, "d_local": 9, "roll": 1},
    {"cand": True, "type": 0, "mode": 0x11, "d_critter": 3, "d_local": 8, "roll": 1},
    {"cand": True, "type": 0, "mode": 1, "d_critter": 5, "d_local": 9, "roll": 1},
    {"cand": True, "type": 0, "mode": 0xC, "d_critter": 5, "d_local": 9, "roll": 1},
    {"cand": True, "type": 1, "mode": 0xC, "d_critter": 25, "d_local": 8, "roll": 1},
    {"cand": True, "type": 1, "mode": 0, "d_critter": 2, "d_local": 9, "roll": 1},
    {"cand": True, "type": 1, "mode": 0, "d_critter": 26, "d_local": 9, "roll": 1},
    {"cand": True, "type": 1, "mode": 0x11, "d_critter": 5, "d_local": 9, "roll": 1},
    {"cand": True, "type": 1, "mode": 1, "d_critter": 5, "d_local": 9, "roll": 1},
    {"cand": True, "type": 0, "mode": 0, "d_critter": 5, "d_local": 7, "roll": 1},
    {"cand": True, "type": 0, "mode": 0, "d_critter": 5, "d_local": 9, "roll": 0},
    {"cand": True, "type": 0, "mode": 0, "d_critter": 4, "d_local": 8, "roll": 2},
]


def make_case(rng):
    return {"cand": rng.random() < 0.9, "type": rng.choice([0, 1, 1, 2]),
            "mode": rng.choice([0, 1, 0xC, 0x11]), "d_critter": rng.choice([2, 3, 4, 10, 25, 26, 30]),
            "d_local": rng.choice([6, 7, 8, 9]), "roll": rng.choice([0, 1, 2])}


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
