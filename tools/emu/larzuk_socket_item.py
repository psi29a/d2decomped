# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_005877c0 (larzuk_socket_item) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python larzuk_socket_item.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_005877c0

FUN_005877c0 (0x005877c0..0x00587823, 100 bytes) is Larzuk's socket
service, ECX the game, EDX the player. It takes the player's quest flags
(FUN_006221a0(player), +0x10 + 4 * the game's difficulty byte +0x6d), sets
quest 0x23 bit 0 with FUN_0065c360, clears its bit 1 with FUN_0065c3a0, and
returns when its bit 0xf (FUN_0065c310) is set or quest 0x1f
(FUN_00543640(game, 0x1f)) exists.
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

FUNC = 0x005877C0
PLAYER_FLAGS = 0x006221A0
SET_BIT = 0x0065C360
CLEAR_BIT = 0x0065C3A0
GET_BIT = 0x0065C310
QUEST_OF = 0x00543640

STATE = {}
CALLS = []


def on_flags(e):
    CALLS.append(("flags", e.arg(0)))
    return STATE["flags"]


def on_set(e):
    CALLS.append(("set", e.arg(0), e.arg(1), e.arg(2)))
    return 0


def on_clear(e):
    CALLS.append(("clear", e.arg(0), e.arg(1), e.arg(2)))
    return 0


def on_get(e):
    CALLS.append(("get", e.arg(0), e.arg(1), e.arg(2)))
    return STATE["bit"]


def on_quest(e):
    CALLS.append(("quest", e.mu.reg_read(UC_X86_REG_ECX), e.mu.reg_read(UC_X86_REG_EDX)))
    return 0 if STATE["qnull"] else STATE["quest"]


def setup(machine):
    machine.hook(PLAYER_FLAGS, on_flags, 1)
    machine.hook(SET_BIT, on_set, 3)
    machine.hook(CLEAR_BIT, on_clear, 3)
    machine.hook(GET_BIT, on_get, 3)
    machine.hook(QUEST_OF, on_quest, 0)


def run_case(machine, case):
    CALLS.clear()
    game = machine.alloc(0x80)
    player = machine.alloc(0x10)
    flags = machine.alloc(0x40)
    quest = machine.alloc(0x20)
    machine.mu.mem_write(game + 0x6D, bytes([case["diff"]]))
    for d in range(4):
        machine.w32(flags + 0x10 + 4 * d, flags + 0x100 * (d + 1))
    STATE["flags"] = flags
    STATE["bit"] = case["bit"]
    STATE["quest"] = quest
    STATE["qnull"] = case["qnull"]
    machine.call(FUNC, ecx=game, edx=player, limit=LIMIT, require_return=True)
    case["_p"] = (game, player, flags)
    return list(CALLS)


def model(case, q=0x23, check=0x1F):
    game, player, flags = case["_p"]
    fb = flags + 0x100 * (case["diff"] + 1)
    calls = [("flags", player), ("set", fb, q, 0), ("clear", fb, q, 1), ("get", fb, q, 0xF)]
    if case["bit"] == 0:
        calls.append(("quest", game, check))
    return calls


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "quest_22":
        return model(case, q=0x22)
    if name == "check_1e":
        return model(case, check=0x1E)
    if name == "bits_swapped":
        calls = model(case)
        calls[1] = ("set", calls[1][1], calls[1][2], 1)
        calls[2] = ("clear", calls[2][1], calls[2][2], 0)
        return calls
    if name == "bit_inverted":
        return model(dict(case, bit=0 if case["bit"] != 0 else 1))
    raise ValueError(name)


MUTATIONS = {
    "quest_22": "quest 0x22 used",
    "check_1e": "quest 0x1e looked up",
    "bits_swapped": "bits 0 and 1 swapped",
    "bit_inverted": "bit 0xf test inverted",
}

FIXED_CASES = [
    {"diff": 0, "bit": 0, "qnull": False},
    {"diff": 1, "bit": 1, "qnull": False},
    {"diff": 2, "bit": 0, "qnull": False},
    {"diff": 3, "bit": 5, "qnull": True},
]


def make_case(rng):
    bit = rng.choice([0, 0, 1, 5])
    return {"diff": rng.randrange(4), "bit": bit, "qnull": bit != 0 and rng.randrange(2) == 0}


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", default=os.environ.get("D2_GAME_EXE", ""))
    ap.add_argument("--count", type=int, default=30)
    ap.add_argument("--seed", type=int, default=636)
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
    print(f"PASS: larzuk_socket_item ({len(cases)} cases, {len(MUTATIONS)} mutants)")


if __name__ == "__main__":
    main()
