# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_004dc710 (unit_shadow_flag) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python unit_shadow_flag.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_004dc710

FUN_004dc710 (0x004dc710..0x004dc796, 135 bytes) takes the unit in ESI
and no stack word (plain RET). A null unit answers 1. Type 2, or a type
above 4, sets bit 0x80 of +0xc8 and answers 1. A player (type 0) that is
not the client player FUN_00463de0 and whose mode +0x10 is neither 0 nor
0x11 goes on; otherwise it sets the bit. A monster (type 1) whose mode is
0 or 0xc sets the bit; otherwise it takes the client player and goes on.
Objects and missiles (types 3 and 4) take the client player and go on.
Going on: no client player sets the bit; a client player whose room
FUN_00620bb0 has FUN_00642840(FUN_0061a1b0(room)) == 0 sets the bit; then
FUN_00622aa0(player, unit, 2) == 0 sets the bit and answers 1. Otherwise
it clears bit 0x80 and answers 0.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
LIMIT = 20000
SEED = 712
NAME = "unit_shadow_flag"

FUNC = 0x004DC710
CLIENT_PLAYER = 0x00463DE0
UNIT_ROOM = 0x00620BB0
ROOM_LEVEL = 0x0061A1B0
LEVEL_CHECK = 0x00642840
UNIT_TEST = 0x00622AA0


class Rig:
    def __init__(self, machine):
        self.machine = machine
        self.case = None
        self.calls = []
        self.unit = machine.alloc(0x100)
        self.player = machine.alloc(0x100)
        machine.hook(CLIENT_PLAYER, self._player, 0)
        machine.hook(UNIT_ROOM, self._room, 1)
        machine.hook(ROOM_LEVEL, self._level, 1)
        machine.hook(LEVEL_CHECK, self._check, 1)
        machine.hook(UNIT_TEST, self._test, 3)

    def _player(self, engine):
        self.calls.append(("player",))
        if self.case["player"] == "null":
            return 0
        if self.case["player"] == "self":
            return self.unit
        return self.player

    def _room(self, engine):
        player = self.unit if self.case["player"] == "self" else self.player
        self.calls.append(("room", engine.arg(0) == player))
        return 0 if self.case["room_null"] else 0x8000

    def _level(self, engine):
        self.calls.append(("level", engine.arg(0)))
        return 0x81

    def _check(self, engine):
        self.calls.append(("check", engine.arg(0)))
        return self.case["check"]

    def _test(self, engine):
        player = self.unit if self.case["player"] == "self" else self.player
        self.calls.append(("test", engine.arg(0) == player,
                           engine.arg(1) == self.unit, engine.arg(2)))
        return self.case["test"]


RIG = None


def setup(machine):
    global RIG
    RIG = Rig(machine)


def run_case(machine, case):
    rig = RIG
    rig.case = case
    rig.calls = []
    machine.w32(rig.unit, case["type"])
    machine.w32(rig.unit + 0x10, case["mode"])
    machine.w32(rig.unit + 0xC8, case["flags"])
    esi = 0 if case["null"] else rig.unit
    answer = machine.call(FUNC, limit=LIMIT, require_return=True, regs={"esi": esi})
    flags = None if case["null"] else machine.r32(rig.unit + 0xC8)
    return answer, rig.calls, flags


def model(case, player_mode=0x11, monster_mode=0xC):
    flags = case["flags"]
    if case["null"]:
        return 1, [], None
    calls = []
    kind = case["type"]
    mode = case["mode"]

    def marked():
        return 1, calls, flags | 0x80

    player_self = case["player"] == "self"
    if kind == 0:
        calls.append(("player",))
        if player_self or mode == 0 or mode == player_mode:
            return marked()
    elif kind == 1:
        if mode == 0 or mode == monster_mode:
            return marked()
        calls.append(("player",))
    elif kind in (3, 4):
        calls.append(("player",))
    else:
        return marked()
    if case["player"] == "null":
        return marked()
    calls.append(("room", True))
    if not case["room_null"]:
        calls.append(("level", 0x8000))
        calls.append(("check", 0x81))
        if case["check"] == 0:
            return marked()
    calls.append(("test", True, True, 2))
    if case["test"] == 0:
        return marked()
    return 0, calls, flags & ~0x80 & 0xFFFFFFFF


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "player_mode_0x10":
        return model(case, player_mode=0x10)
    if name == "monster_mode_0xb":
        return model(case, monster_mode=0xB)
    if name == "type_2_goes_on":
        if not case["null"] and case["type"] == 2:
            return model(dict(case, type=3))
        return model(case)
    if name == "clear_sets":
        answer, calls, flags = model(case)
        if answer == 0:
            return answer, calls, flags | 0x80
        return answer, calls, flags
    raise ValueError(name)


MUTATIONS = {
    "player_mode_0x10": "player mode 0x10 treated as mode 0x11",
    "monster_mode_0xb": "monster mode 0xb treated as mode 0xc",
    "type_2_goes_on": "missile type 2 goes on like an object",
    "clear_sets": "success path sets bit 0x80 instead of clearing it",
}

BASE = {"null": False, "type": 3, "mode": 1, "flags": 0x80, "player": "other",
        "room_null": False, "check": 1, "test": 1}

FIXED_CASES = [
    dict(BASE),
    dict(BASE, flags=0x1234),
    dict(BASE, null=True),
    dict(BASE, type=2),
    dict(BASE, type=5),
    dict(BASE, type=0, player="self"),
    dict(BASE, type=0, mode=0),
    dict(BASE, type=0, mode=0x11),
    dict(BASE, type=0, mode=0x10),
    dict(BASE, type=1, mode=0),
    dict(BASE, type=1, mode=0xC),
    dict(BASE, type=1, mode=0xB),
    dict(BASE, type=4, player="null"),
    dict(BASE, room_null=True),
    dict(BASE, check=0),
    dict(BASE, test=0),
]


def make_case(rng):
    return {"null": rng.random() < 0.05, "type": rng.randrange(0, 6),
            "mode": rng.choice([0, 1, 0xB, 0xC, 0x10, 0x11]),
            "flags": rng.choice([0, 0x80, 0x1234]),
            "player": rng.choice(["other", "other", "other", "self", "null"]),
            "room_null": rng.random() < 0.2, "check": rng.choice([0, 1]),
            "test": rng.choice([0, 1])}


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
