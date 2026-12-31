# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00596490 (andariel_portal_players) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python andariel_portal_players.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_00596490

FUN_00596490 (0x00596490..0x005964f0, 97 bytes) opens a town portal at a
player for Andariel's timer: ECX the game, EDX the player, one unused stack
argument (ret 4). It returns 0 when the player's room (FUN_00620bb0(player))
is null or the room's level (FUN_0061a1b0(room)) is not 0x25. Otherwise it
reads the player's position with FUN_00620870(player, &xy) and calls
FUN_0056d130(room, x, y, 1, 0, 0x3b, 0) with ECX the game and EDX the
player, then returns 1. The callees are stubbed and recorded.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EBP

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
LIMIT = 4000

FUNC = 0x00596490
UNIT_ROOM = 0x00620BB0
ROOM_LEVEL = 0x0061A1B0
UNIT_POS = 0x00620870
MAKE_PORTAL = 0x0056D130

STATE = {}
CALLS = []


def on_room(e):
    CALLS.append(("room", e.arg(0)))
    return 0 if STATE["rnull"] else STATE["room"]


def on_level(e):
    CALLS.append(("level", e.arg(0)))
    return STATE["level"]


def on_pos(e):
    out = e.arg(1)
    e.w32(out, STATE["x"])
    e.w32(out + 4, STATE["y"])
    local = "position buffer" if out == e.mu.reg_read(UC_X86_REG_EBP) - 8 else out
    CALLS.append(("pos", e.arg(0), local))
    return 0


def on_portal(e):
    CALLS.append(("portal", e.mu.reg_read(UC_X86_REG_ECX), e.mu.reg_read(UC_X86_REG_EDX),
                  e.arg(0), e.arg(1), e.arg(2), e.arg(3), e.arg(4), e.arg(5), e.arg(6)))
    return 0


def setup(machine):
    machine.hook(UNIT_ROOM, on_room, 1)
    machine.hook(ROOM_LEVEL, on_level, 1)
    machine.hook(UNIT_POS, on_pos, 2)
    machine.hook(MAKE_PORTAL, on_portal, 7)


def run_case(machine, case):
    CALLS.clear()
    room = machine.alloc(0x10)
    player = machine.alloc(0x10)
    STATE["room"] = room
    STATE["rnull"] = case["rnull"]
    STATE["level"] = case["level"]
    STATE["x"] = case["x"]
    STATE["y"] = case["y"]
    eax = machine.call(FUNC, case["arg"], ecx=case["game"], edx=player, limit=LIMIT, require_return=True)
    case["_player"] = player
    case["_room"] = room
    return eax, list(CALLS)


def model(case, level=0x25, cls=0x3B):
    player, room = case["_player"], case["_room"]
    calls = [("room", player)]
    if case["rnull"]:
        return 0, calls
    calls.append(("level", room))
    if case["level"] != level:
        return 0, calls
    calls.append(("pos", player, "position buffer"))
    calls.append(("portal", case["game"], player, room, case["x"], case["y"], 1, 0, cls, 0))
    return 1, calls


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "level_24":
        return model(case, level=0x24)
    if name == "class_3a":
        return model(case, cls=0x3A)
    if name == "returns_0":
        eax, calls = model(case)
        return 0, calls
    if name == "xy_swapped":
        eax, calls = model(case)
        calls = [c if c[0] != "portal" else c[:4] + (c[5], c[4]) + c[6:] for c in calls]
        return eax, calls
    raise ValueError(name)


MUTATIONS = {
    "level_24": "level 0x24 accepted",
    "class_3a": "portal object 0x3a",
    "returns_0": "returns 0 after opening the portal",
    "xy_swapped": "x and y passed swapped",
}

FIXED_CASES = [
    {"rnull": False, "level": 0x25, "x": 0x111, "y": 0x222, "game": 0x9000, "arg": 1},
    {"rnull": False, "level": 0x24, "x": 0x111, "y": 0x222, "game": 0x9000, "arg": 1},
    {"rnull": True, "level": 0x25, "x": 1, "y": 2, "game": 0x9000, "arg": 1},
    {"rnull": False, "level": 0x26, "x": 1, "y": 2, "game": 0x9000, "arg": 1},
]


def make_case(rng):
    return {"rnull": rng.randrange(6) == 0, "level": rng.choice([0x25, 0x25, 0x24, 0x26, rng.randrange(1 << 32)]),
            "x": rng.randrange(1 << 32), "y": rng.randrange(1 << 32), "game": rng.randrange(1 << 32),
            "arg": rng.randrange(1 << 32)}


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", default=os.environ.get("D2_GAME_EXE", ""))
    ap.add_argument("--count", type=int, default=30)
    ap.add_argument("--seed", type=int, default=626)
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
    print(f"PASS: andariel_portal_players ({len(cases)} cases, {len(MUTATIONS)} mutants)")


if __name__ == "__main__":
    main()
