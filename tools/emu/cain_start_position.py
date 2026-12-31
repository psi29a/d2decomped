# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_005940e0 (cain_start_position) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python cain_start_position.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_005940e0

FUN_005940e0 (0x005940e0..0x0059413e, 95 bytes) is the InitFn of the
camp's cain start position object, ECX the object (+0 the game, +4 the
player or null, +8, +0x14 x, +0x18 y). It finds quest 4 with
FUN_00543640(game, 4) and returns when that is null. Otherwise, with the
quest record [quest + 0x18]: +0x6c gets the player's id (+0xc), or -1 when
there is no player; +0x70 gets 1; +0x84 and +0x88 get the object's x and y.
When the record's byte +0x52 is 1 and its byte +0x51 is 0, it calls
FUN_00592960(game, x, y) with ECX x, EDX game and ESI the object's +8.
The callees are stubbed and recorded.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_ESI

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
LIMIT = 4000

FUNC = 0x005940E0
QUEST_OF = 0x00543640
PLACE_CAIN = 0x00592960

STATE = {}
CALLS = []


def on_quest(e):
    CALLS.append(("quest", e.mu.reg_read(UC_X86_REG_ECX), e.mu.reg_read(UC_X86_REG_EDX)))
    return 0 if STATE["qnull"] else STATE["quest"]


def on_place(e):
    CALLS.append(("place", e.mu.reg_read(UC_X86_REG_ECX), e.mu.reg_read(UC_X86_REG_EDX),
                  e.mu.reg_read(UC_X86_REG_ESI), e.arg(0), e.arg(1), e.arg(2)))
    return 0


def setup(machine):
    machine.hook(QUEST_OF, on_quest, 0)
    machine.hook(PLACE_CAIN, on_place, 3)


OFFS = (0x6C, 0x84, 0x88)


def run_case(machine, case):
    CALLS.clear()
    obj = machine.alloc(0x20)
    player = machine.alloc(0x10)
    quest = machine.alloc(0x20)
    rec = machine.alloc(0x90)
    machine.w32(obj, case["game"])
    machine.w32(obj + 4, 0 if case["pnull"] else player)
    machine.w32(obj + 8, case["o8"])
    machine.w32(obj + 0x14, case["x"])
    machine.w32(obj + 0x18, case["y"])
    machine.w32(player + 0xC, case["pid"])
    machine.w32(quest + 0x18, rec)
    for off in OFFS:
        machine.w32(rec + off, case["init"])
    machine.mu.mem_write(rec + 0x70, bytes([case["init"] & 0xFF]))
    machine.mu.mem_write(rec + 0x52, bytes([case["b52"]]))
    machine.mu.mem_write(rec + 0x51, bytes([case["b51"]]))
    STATE["quest"] = quest
    STATE["qnull"] = case["qnull"]
    machine.call(FUNC, ecx=obj, limit=LIMIT, require_return=True)
    vals = tuple(machine.r32(rec + off) for off in OFFS) + (machine.read(rec + 0x70, 1)[0],)
    case["_p"] = (obj, player)
    return vals, list(CALLS)


def model(case, qid=4, flag=1):
    obj, player = case["_p"]
    calls = [("quest", case["game"], qid)]
    init = case["init"]
    if case["qnull"]:
        return (init, init, init, init & 0xFF), calls
    who = 0xFFFFFFFF if case["pnull"] else case["pid"]
    if case["b52"] == flag and case["b51"] == 0:
        calls.append(("place", case["x"], case["game"], case["o8"], case["game"], case["x"], case["y"]))
    return (who, case["x"], case["y"], 1), calls


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "quest_5":
        return model(case, qid=5)
    if name == "flag_2":
        return model(case, flag=2)
    if name == "null_player_0":
        vals, calls = model(case)
        if not case["qnull"] and case["pnull"]:
            vals = (0,) + vals[1:]
        return vals, calls
    if name == "xy_swapped":
        vals, calls = model(case)
        if not case["qnull"]:
            vals = (vals[0], case["y"], case["x"], vals[3])
        return vals, calls
    raise ValueError(name)


MUTATIONS = {
    "quest_5": "quest 5 looked up",
    "flag_2": "record +0x52 compared with 2",
    "null_player_0": "no player stores 0 at +0x6c",
    "xy_swapped": "x and y stored swapped",
}

FIXED_CASES = [
    {"game": 0x5000, "pnull": False, "o8": 0x77, "x": 0x10, "y": 0x20, "pid": 0x99, "init": 1, "b52": 1, "b51": 0, "qnull": False},
    {"game": 0x5000, "pnull": False, "o8": 0x77, "x": 0x10, "y": 0x20, "pid": 0x99, "init": 1, "b52": 1, "b51": 1, "qnull": False},
    {"game": 0x5000, "pnull": False, "o8": 0x77, "x": 0x10, "y": 0x20, "pid": 0x99, "init": 0x5555, "b52": 1, "b51": 0, "qnull": False},
    {"game": 0x5000, "pnull": True, "o8": 0x77, "x": 0x10, "y": 0x20, "pid": 0x99, "init": 0x5555, "b52": 1, "b51": 0, "qnull": False},
    {"game": 0x5000, "pnull": False, "o8": 0x77, "x": 0x10, "y": 0x20, "pid": 0x99, "init": 0x5555, "b52": 2, "b51": 0, "qnull": False},
    {"game": 0x5000, "pnull": False, "o8": 0x77, "x": 0x10, "y": 0x20, "pid": 0x99, "init": 0x5555, "b52": 1, "b51": 1, "qnull": False},
    {"game": 0x5000, "pnull": False, "o8": 0x77, "x": 0x10, "y": 0x20, "pid": 0x99, "init": 0x5555, "b52": 1, "b51": 0, "qnull": True},
]


def make_case(rng):
    return {"game": rng.randrange(1, 1 << 32), "pnull": rng.randrange(3) == 0, "o8": rng.randrange(1 << 32),
            "x": rng.randrange(1 << 32), "y": rng.randrange(1 << 32), "pid": rng.randrange(1 << 32),
            "init": rng.randrange(1 << 32), "b52": rng.choice([0, 1, 1, 2]), "b51": rng.choice([0, 0, 1]),
            "qnull": rng.randrange(6) == 0}


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", default=os.environ.get("D2_GAME_EXE", ""))
    ap.add_argument("--count", type=int, default=30)
    ap.add_argument("--seed", type=int, default=622)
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
    print(f"PASS: cain_start_position ({len(cases)} cases, {len(MUTATIONS)} mutants)")


if __name__ == "__main__":
    main()
