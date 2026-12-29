# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0058d560 (summit_death_reset) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python summit_death_reset.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_0058d560

FUN_0058d560 (0x0058d560..0x0058d5dc, 125 bytes) handles a player's death on
the Summit, fastcall game ECX, player EDX. It returns unless the player's
room (FUN_00620bb0) is on level 0x78 (FUN_0061a1b0) and quest record 0x23
(FUN_00543640) exists and is open (byte +9 != 0). With its data (+0x18)
dword +0xc zero, byte +0 clear and byte +0x11 set, it clears data +0x54,
counts with FUN_005537d0(game, 0, 0, 0x58d510), and when +0x54 is still
zero clears data bytes +0x11 and +0x10 and calls FUN_0058c000(game,
record). The callees are stubbed and recorded.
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
SEED = 689
NAME = "summit_death_reset"

FUNC = 0x0058D560
UNIT_ROOM = 0x00620BB0
ROOM_LEVEL = 0x0061A1B0
GET_RECORD = 0x00543640
COUNT = 0x005537D0
PUT_BACK = 0x0058C000
CALLBACK = 0x0058D510

STATE = {}
CALLS = []


def on_room(e):
    CALLS.append(("room", e.arg(0) == STATE["player"]))
    return STATE["room"]


def on_level(e):
    CALLS.append(("level", e.arg(0) == STATE["room"]))
    return STATE["level"]


def on_get(e):
    CALLS.append(("get", e.mu.reg_read(UC_X86_REG_ECX) == STATE["game"], e.mu.reg_read(UC_X86_REG_EDX)))
    return STATE["record"]


def on_count(e):
    CALLS.append(("count", e.mu.reg_read(UC_X86_REG_ECX) == STATE["game"], e.mu.reg_read(UC_X86_REG_EDX),
                  e.arg(0), e.arg(1), e.r32(STATE["data"] + 0x54)))
    if STATE["others"]:
        e.w32(STATE["data"] + 0x54, STATE["others"])
    return 0


def on_put(e):
    CALLS.append(("put", e.arg(0) == STATE["game"], e.arg(1) == STATE["record"],
                  e.read(STATE["data"] + 0x10, 2).hex()))
    return 0


def setup(machine):
    machine.hook(UNIT_ROOM, on_room, 1)
    machine.hook(ROOM_LEVEL, on_level, 1)
    machine.hook(GET_RECORD, on_get, 0)
    machine.hook(COUNT, on_count, 2)
    machine.hook(PUT_BACK, on_put, 2)


def run_case(machine, case):
    CALLS.clear()
    game = machine.alloc(0x20)
    player = machine.alloc(0x20)
    room = machine.alloc(0x20) if case["room"] else 0
    record = machine.alloc(0x20) if case["record"] else 0
    data = machine.alloc(0x60)
    if record:
        machine.w32(record + 0x18, data)
        machine.mu.mem_write(record + 9, bytes([case["open"]]))
    machine.w32(data + 0xC, case["dc"])
    machine.mu.mem_write(data, bytes([case["d0"]]))
    machine.mu.mem_write(data + 0x10, bytes([0xEE, case["d11"]]))
    machine.w32(data + 0x54, 0xEEEEEEEE)
    STATE.update(game=game, player=player, room=room, record=record, data=data, level=case["level"],
                 others=case["others"])
    machine.call(FUNC, ecx=game, edx=player, limit=LIMIT, require_return=True)
    after = (machine.read(data + 0x10, 2).hex(), machine.r32(data + 0x54))
    return after, list(CALLS)


def model(case, level_id=0x78, quest=0x23):
    calls = [("room", True)]
    before = ((bytes([0xEE, case["d11"]])).hex(), 0xEEEEEEEE)
    if not case["room"]:
        return before, calls
    calls.append(("level", True))
    if case["level"] != level_id:
        return before, calls
    calls.append(("get", True, quest))
    if not case["record"] or case["open"] == 0:
        return before, calls
    if case["dc"] != 0 or case["d0"] != 0 or case["d11"] == 0:
        return before, calls
    calls.append(("count", True, 0, 0, CALLBACK, 0))
    if case["others"]:
        return (before[0], case["others"]), calls
    calls.append(("put", True, True, "0000"))
    return ("0000", 0), calls


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "level_0x79":
        return model(case, level_id=0x79)
    if name == "quest_0x24":
        return model(case, quest=0x24)
    if name == "others_ignored":
        return model(dict(case, others=0))
    if name == "byte_11_clear_required":
        altered = dict(case)
        altered["d11"] = 0 if case["d11"] != 0 else 1
        after, calls = model(altered)
        if after[0] == "0000" and case["d11"] != 0:
            pass
        return after, calls
    raise ValueError(name)


MUTATIONS = {
    "level_0x79": "level 0x79 required instead of 0x78",
    "quest_0x24": "quest record 0x24 looked up instead of 0x23",
    "others_ignored": "reset done even when another player is counted",
    "byte_11_clear_required": "data byte +0x11 tested for zero instead of non-zero",
}

FIXED_CASES = [
    {"room": False, "level": 0x78, "record": True, "open": 1, "dc": 0, "d0": 0, "d11": 1, "others": 0},
    {"room": True, "level": 0x77, "record": True, "open": 1, "dc": 0, "d0": 0, "d11": 1, "others": 0},
    {"room": True, "level": 0x78, "record": False, "open": 1, "dc": 0, "d0": 0, "d11": 1, "others": 0},
    {"room": True, "level": 0x78, "record": True, "open": 0, "dc": 0, "d0": 0, "d11": 1, "others": 0},
    {"room": True, "level": 0x78, "record": True, "open": 1, "dc": 1, "d0": 0, "d11": 1, "others": 0},
    {"room": True, "level": 0x78, "record": True, "open": 1, "dc": 0, "d0": 1, "d11": 1, "others": 0},
    {"room": True, "level": 0x78, "record": True, "open": 1, "dc": 0, "d0": 0, "d11": 0, "others": 0},
    {"room": True, "level": 0x78, "record": True, "open": 1, "dc": 0, "d0": 0, "d11": 1, "others": 0},
    {"room": True, "level": 0x78, "record": True, "open": 1, "dc": 0, "d0": 0, "d11": 1, "others": 2},
    {"room": True, "level": 0x78, "record": True, "open": 1, "dc": 0, "d0": 0, "d11": 3, "others": 0},
]


def make_case(rng):
    return {"room": rng.random() < 0.85, "level": rng.choice([0x78, 0x78, 0x78, 0x79]),
            "record": rng.random() < 0.85, "open": rng.choice([0, 1, 1]), "dc": rng.choice([0, 0, 1]),
            "d0": rng.choice([0, 0, 1]), "d11": rng.choice([0, 1, 1, 3]), "others": rng.choice([0, 0, 1, 2])}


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
