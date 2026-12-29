# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00473c40 (level_rain_check) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python level_rain_check.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_00473c40

FUN_00473c40 (0x00473c40..0x00473c7f, 64 bytes) takes no argument. When
DAT_007a8a14 is nonzero it returns 0. Otherwise it gets the client player
(FUN_00463de0) and, when there is one, its room (FUN_00620bb0), the room's
level id (FUN_0061a1b0), and asks levels_rain (FUN_0061dba0) for that level.
It returns 1 when that AL is nonzero and 0 otherwise, after also calling
levels_mud (FUN_0061dc20) with the same level id, whose result is unused.
With no client player it returns 0.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
LIMIT = 4000

FUNC = 0x00473C40
DISABLE = 0x007A8A14
PLAYER = 0x00463DE0
ROOM = 0x00620BB0
LEVEL = 0x0061A1B0
RAIN = 0x0061DBA0
MUD = 0x0061DC20


class Rig:
    def __init__(self, machine, case):
        self.reset(case)
        machine.hook(PLAYER, self._on_player, 0)
        machine.hook(ROOM, self._on_room, 1)
        machine.hook(LEVEL, self._on_level, 1)
        machine.hook(RAIN, self._on_rain, 1)
        machine.hook(MUD, self._on_mud, 1)

    def reset(self, case):
        self.calls = []
        self.case = case

    def _on_player(self, e):
        self.calls.append(("player",))
        return 0 if self.case["player"] is None else self.case["player"]

    def _on_room(self, e):
        self.calls.append(("room", e.arg(0)))
        return self.case["room"]

    def _on_level(self, e):
        self.calls.append(("level", e.arg(0)))
        return self.case["level"]

    def _on_rain(self, e):
        self.calls.append(("rain", e.arg(0)))
        return self.case["rain"]

    def _on_mud(self, e):
        self.calls.append(("mud", e.arg(0)))
        return self.case["mud"]


def run_case(machine, case):
    machine.w32(DISABLE, case["disable"])
    rig = getattr(machine, "_oracle_rig", None)
    if rig is None:
        rig = Rig(machine, case)
        machine._oracle_rig = rig
    else:
        rig.reset(case)
    eax = machine.call(FUNC, limit=LIMIT, require_return=True)
    return eax, rig.calls


def model(case, use_mud=False, invert=False, ignore_disable=False, no_mud=False):
    if case["disable"] != 0 and not ignore_disable:
        return 0, []
    calls = [("player",)]
    if case["player"] is None:
        return 0, calls
    calls.append(("room", case["player"]))
    calls.append(("level", case["room"]))
    calls.append(("rain", case["level"]))
    src = case["mud"] if use_mud else case["rain"]
    res = 1 if (src & 0xFF) != 0 else 0
    if invert:
        res = 1 - res
    if not no_mud:
        calls.append(("mud", case["level"]))
    return res, calls


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "use_mud":
        return model(case, use_mud=True)
    if name == "inverted":
        return model(case, invert=True)
    if name == "ignore_disable":
        return model(case, ignore_disable=True)
    if name == "no_mud_call":
        return model(case, no_mud=True)
    raise ValueError(name)


MUTATIONS = {
    "use_mud": "result taken from levels_mud",
    "inverted": "result inverted",
    "ignore_disable": "DAT_007a8a14 ignored",
    "no_mud_call": "levels_mud not called",
}

FIXED_CASES = [
    {"disable": 1, "player": 0x1000, "room": 0x2000, "level": 3, "rain": 1, "mud": 0},
    {"disable": 0, "player": None, "room": 0x2000, "level": 3, "rain": 1, "mud": 0},
    {"disable": 0, "player": 0x1000, "room": 0x2000, "level": 3, "rain": 1, "mud": 0},
    {"disable": 0, "player": 0x1000, "room": 0x2000, "level": 4, "rain": 0, "mud": 1},
    {"disable": 0, "player": 0x1004, "room": 0x2004, "level": 9, "rain": 0x100, "mud": 1},
    {"disable": 0, "player": 0x1008, "room": 0x2008, "level": 9, "rain": 0x80, "mud": 0},
]


def make_case(rng):
    return {"disable": rng.choice([0, 0, 0, 1]), "player": rng.choice([None, 0x1000, 0x12340]),
            "room": rng.choice([0x2000, 0x23450]), "level": rng.randrange(0, 130),
            "rain": rng.choice([0, 1, 2, 0x100]), "mud": rng.choice([0, 1])}

def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", default=os.environ.get("D2_GAME_EXE", ""))
    ap.add_argument("--count", type=int, default=30)
    ap.add_argument("--seed", type=int, default=554)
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
    results = []
    fails = []
    for idx, case in enumerate(cases):
        actual = run_case(machine, case)
        results.append(actual)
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
    print(f"PASS: level_rain_check ({len(cases)} cases, {len(MUTATIONS)} mutants)")


if __name__ == "__main__":
    main()
