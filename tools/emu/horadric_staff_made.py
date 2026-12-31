# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0059e5c0 (horadric_staff_made) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python horadric_staff_made.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_0059e5c0

FUN_0059e5c0 (0x0059e5c0..0x0059e622, 99 bytes) marks the Horadric Staff
made: ECX the game, EDX the player. It finds quest 9 with FUN_00543640(game,
9); when found, the quest record [quest + 0x18] gets byte +0x2a = 1, dwords
+0x18 and +0x24 decremented, dword +0x1c incremented, and +0x2c the player's
id (+0xc), or -1 without a player. It then takes the player's quest flags
(FUN_006221a0(player), +0x10 + 4 * the game's difficulty byte +0x6d), calls
FUN_005455b0(game, player), sets quest bit with FUN_0065c360(flags, 0xa,
0xb) and tail-jumps to FUN_0059b660(ECX the game). The callees are stubbed
and recorded.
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

FUNC = 0x0059E5C0
QUEST_OF = 0x00543640
PLAYER_FLAGS = 0x006221A0
QUEST_UPDATE = 0x005455B0
SET_BIT = 0x0065C360
TAIL = 0x0059B660

STATE = {}
CALLS = []


def on_quest(e):
    CALLS.append(("quest", e.mu.reg_read(UC_X86_REG_ECX), e.mu.reg_read(UC_X86_REG_EDX)))
    return 0 if STATE["qnull"] else STATE["quest"]


def on_flags(e):
    CALLS.append(("flags", e.arg(0)))
    return STATE["flags"]


def on_update(e):
    CALLS.append(("update", e.mu.reg_read(UC_X86_REG_ECX), e.mu.reg_read(UC_X86_REG_EDX)))
    return 0


def on_bit(e):
    CALLS.append(("bit", e.arg(0), e.arg(1), e.arg(2)))
    return 0


def on_tail(e):
    CALLS.append(("tail", e.mu.reg_read(UC_X86_REG_ECX)))
    return 0


def setup(machine):
    machine.hook(QUEST_OF, on_quest, 0)
    machine.hook(PLAYER_FLAGS, on_flags, 1)
    machine.hook(QUEST_UPDATE, on_update, 0)
    machine.hook(SET_BIT, on_bit, 3)
    machine.hook(TAIL, on_tail, 0)


OFFS = (0x18, 0x1C, 0x24, 0x2C)


def run_case(machine, case):
    CALLS.clear()
    game = machine.alloc(0x80)
    player = machine.alloc(0x10)
    quest = machine.alloc(0x20)
    rec = machine.alloc(0x40)
    flags = machine.alloc(0x40)
    machine.mu.mem_write(game + 0x6D, bytes([case["diff"]]))
    machine.w32(player + 0xC, case["pid"])
    machine.w32(quest + 0x18, rec)
    for off, v in zip(OFFS, case["vals"], strict=True):
        machine.w32(rec + off, v)
    machine.mu.mem_write(rec + 0x2A, bytes([case["b2a"]]))
    for d in range(4):
        machine.w32(flags + 0x10 + 4 * d, flags + 0x100 * (d + 1))
    STATE["quest"] = quest
    STATE["qnull"] = case["qnull"]
    STATE["flags"] = flags
    pp = 0 if case["pnull"] else player
    machine.call(FUNC, ecx=game, edx=pp, limit=LIMIT, require_return=True)
    vals = tuple(machine.r32(rec + off) for off in OFFS) + (machine.read(rec + 0x2A, 1)[0],)
    case["_p"] = (game, player, flags)
    return vals, list(CALLS)


def model(case, qid=9, bit_a=0xA):
    game, player, flags = case["_p"]
    pp = 0 if case["pnull"] else player
    v18, v1c, v24, v2c = case["vals"]
    b2a = case["b2a"]
    calls = [("quest", game, qid)]
    if not case["qnull"]:
        who = 0xFFFFFFFF if case["pnull"] else case["pid"]
        v18 = (v18 - 1) & 0xFFFFFFFF
        v24 = (v24 - 1) & 0xFFFFFFFF
        v1c = (v1c + 1) & 0xFFFFFFFF
        v2c = who
        b2a = 1
    fb = flags + 0x100 * (case["diff"] + 1)
    calls.append(("flags", pp))
    calls.append(("update", game, pp))
    calls.append(("bit", fb, bit_a, 0xB))
    calls.append(("tail", game))
    return (v18, v1c, v24, v2c, b2a), calls


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "quest_8":
        return model(case, qid=8)
    if name == "bit_9":
        return model(case, bit_a=9)
    if name == "inc_18":
        vals, calls = model(case)
        if not case["qnull"]:
            vals = ((case["vals"][0] + 1) & 0xFFFFFFFF,) + vals[1:]
        return vals, calls
    if name == "null_player_0":
        vals, calls = model(case)
        if not case["qnull"] and case["pnull"]:
            vals = vals[:3] + (0,) + vals[4:]
        return vals, calls
    raise ValueError(name)


MUTATIONS = {
    "quest_8": "quest 8 looked up",
    "bit_9": "quest bit 9 set",
    "inc_18": "record +0x18 incremented",
    "null_player_0": "no player stores 0 at +0x2c",
}

FIXED_CASES = [
    {"diff": 0, "pid": 0x55, "vals": [10, 20, 30, 40], "b2a": 1, "qnull": False, "pnull": False},
    {"diff": 0, "pid": 0x55, "vals": [10, 20, 30, 40], "b2a": 0, "qnull": False, "pnull": False},
    {"diff": 2, "pid": 0x55, "vals": [0, 0, 0, 40], "b2a": 7, "qnull": False, "pnull": True},
    {"diff": 1, "pid": 0x55, "vals": [10, 20, 30, 40], "b2a": 0, "qnull": True, "pnull": False},
    {"diff": 3, "pid": 0x66, "vals": [1, 2, 3, 4], "b2a": 0, "qnull": True, "pnull": True},
]


def make_case(rng):
    return {"diff": rng.randrange(4), "pid": rng.randrange(1 << 32),
            "vals": [rng.randrange(1 << 32) for _ in OFFS], "b2a": rng.randrange(256),
            "qnull": rng.randrange(4) == 0, "pnull": rng.randrange(4) == 0}


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", default=os.environ.get("D2_GAME_EXE", ""))
    ap.add_argument("--count", type=int, default=30)
    ap.add_argument("--seed", type=int, default=632)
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
    print(f"PASS: horadric_staff_made ({len(cases)} cases, {len(MUTATIONS)} mutants)")


if __name__ == "__main__":
    main()
