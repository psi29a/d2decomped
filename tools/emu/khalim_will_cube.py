# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_005b86e0 (khalim_will_cube) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python khalim_will_cube.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_005b86e0

FUN_005b86e0 (0x005b86e0..0x005b8732, 83 bytes) is Khalim's Will made in the
Cube, ECX the game. It takes the player's quest flags, the dword at player
data (FUN_006221a0 of the pushed EDX) +0x10 + 4 * difficulty (byte game
+0x6d), and reads bits 0 and, when that is 0, 1 of quest 0x12 with
FUN_0065c310 (the results are not used). It looks up quest record 0x10 with
FUN_00543640 (EDX 0x10, ECX the game); when the record exists, the dwords at
its data (+0x18) +0x10, +0x18, +0x14 and +0x1c are decremented and +0x20 is
incremented. The callees are stubbed and recorded.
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

FUNC = 0x005B86E0
PLAYER_DATA = 0x006221A0
GET_BIT = 0x0065C310
GET_QUEST = 0x00543640

STATE = {}
CALLS = []


def on_player_data(e):
    CALLS.append(("player_data", e.arg(0)))
    return STATE["pdata"]


def on_get_bit(e):
    CALLS.append(("bit", e.arg(0), e.arg(1), e.arg(2)))
    return STATE["bits"].get(e.arg(2), 0)


def on_get_quest(e):
    CALLS.append(("quest", e.mu.reg_read(UC_X86_REG_ECX), e.mu.reg_read(UC_X86_REG_EDX)))
    return STATE["rec"]


def setup(machine):
    machine.hook(PLAYER_DATA, on_player_data, 1)
    machine.hook(GET_BIT, on_get_bit, 3)
    machine.hook(GET_QUEST, on_get_quest, 0)


FIELDS = (0x10, 0x14, 0x18, 0x1C, 0x20)


def run_case(machine, case):
    CALLS.clear()
    game = machine.alloc(0x80)
    pdata = machine.alloc(0x40)
    flags = machine.alloc(0x40)
    rec = machine.alloc(0x20)
    data = machine.alloc(0x40)
    machine.mu.mem_write(game + 0x6D, bytes([case["diff"]]))
    for d in range(4):
        machine.w32(pdata + 0x10 + 4 * d, flags + 0x10 * d if d == case["diff"] else 0)
    machine.w32(rec + 0x18, data)
    for off, v in zip(FIELDS, case["vals"], strict=True):
        machine.w32(data + off, v)
    STATE["pdata"] = pdata
    STATE["bits"] = {0: case["bit0"], 1: case["bit1"]}
    STATE["rec"] = 0 if case["null"] else rec
    machine.call(FUNC, ecx=game, edx=case["player"], limit=LIMIT, require_return=True)
    after = tuple(machine.r32(data + off) for off in FIELDS)
    case["_flags"] = {d: flags + 0x10 * d for d in range(4)}
    case["_run"] = (game, after, list(CALLS))
    return after, list(CALLS)


def model(case, game, quest=0x10, word=0x12, second=1, order=(0x10, 0x14, 0x18, 0x1C)):
    calls = [("player_data", case["player"])]
    flags = STATE_FLAGS[case["diff"]]
    calls.append(("bit", flags, word, 0))
    if case["bit0"] == 0:
        calls.append(("bit", flags, word, second))
    calls.append(("quest", game, quest))
    vals = dict(zip(FIELDS, case["vals"], strict=True))
    if not case["null"]:
        for off in order:
            vals[off] = (vals[off] - 1) & 0xFFFFFFFF
        vals[0x20] = (vals[0x20] + 1) & 0xFFFFFFFF
    return tuple(vals[off] for off in FIELDS), calls


STATE_FLAGS = {}


def predict(case):
    game, _, calls = case["_run"]
    STATE_FLAGS.clear()
    STATE_FLAGS.update(case["_flags"])
    return model(case, game)


def mutated_predict(name, case):
    game = case["_run"][0]
    STATE_FLAGS.clear()
    STATE_FLAGS.update(case["_flags"])
    if name == "quest_11":
        return model(case, game, quest=0x11)
    if name == "word_13":
        return model(case, game, word=0x13)
    if name == "second_bit_2":
        return model(case, game, second=2)
    if name == "incremented":
        vals = [(v + 2) & 0xFFFFFFFF for v in case["vals"]]
        return model(dict(case, vals=vals), game)
    if name == "always_second":
        forced = dict(case, bit0=0)
        return model(forced, game)
    raise ValueError(name)


MUTATIONS = {
    "quest_11": "quest record 0x11 looked up",
    "word_13": "quest word 0x13 read",
    "second_bit_2": "bit 2 read instead of bit 1",
    "incremented": "the four data dwords incremented",
    "always_second": "bit 1 read even when bit 0 is set",
}

FIXED_CASES = [
    {"diff": 0, "player": 0x1111, "bit0": 1, "bit1": 0, "null": False, "vals": [5, 6, 7, 8, 9]},
    {"diff": 1, "player": 0x2222, "bit0": 0, "bit1": 1, "null": False, "vals": [0, 0, 0, 0, 0]},
    {"diff": 2, "player": 0x3333, "bit0": 0, "bit1": 0, "null": True, "vals": [1, 2, 3, 4, 5]},
    {"diff": 2, "player": 0x4444, "bit0": 2, "bit1": 0, "null": False,
     "vals": [0xFFFFFFFF, 0x80000000, 1, 0, 0xFFFFFFFF]},
    {"diff": 3, "player": 0x5555, "bit0": 0, "bit1": 7, "null": False, "vals": [9, 9, 9, 9, 9]},
]


def make_case(rng):
    return {"diff": rng.randrange(4), "player": rng.randrange(1 << 32),
            "bit0": rng.choice([0, 0, 1, 2]), "bit1": rng.choice([0, 1]),
            "null": rng.randrange(4) == 0,
            "vals": [rng.choice([0, 1, 5, 0xFFFFFFFF, rng.randrange(1 << 32)]) for _ in FIELDS]}


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", default=os.environ.get("D2_GAME_EXE", ""))
    ap.add_argument("--count", type=int, default=30)
    ap.add_argument("--seed", type=int, default=598)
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
    print(f"PASS: khalim_will_cube ({len(cases)} cases, {len(MUTATIONS)} mutants)")


if __name__ == "__main__":
    main()
