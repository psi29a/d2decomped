# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0046b0d0 (den_beams_walk) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python den_beams_walk.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_0046b0d0

FUN_0046b0d0 (0x0046b0d0..0x0046b0fb, 44 bytes) takes no argument and returns
nothing meaningful. It asks FUN_0061a180 for the room list of the client act
pointer DAT_007a0634, then walks that list through the next pointer at room
+0x7c. For each room it asks FUN_0061a1b0 for the room's level id and, when
that id is 8 (the Den of Evil), calls FUN_0046af70 with the room.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
LIMIT = 4000


FUNC = 0x0046B0D0
ACT_PTR = 0x007A0634
ROOM_LIST = 0x0061A180
ROOM_LEVEL_ID = 0x0061A1B0
DEN_BEAMS = 0x0046AF70
NEXT_OFF = 0x7C
DEN_LEVEL = 8


class Rig:
    def __init__(self, machine, head, levels):
        self.reset(head, levels)
        machine.hook(ROOM_LIST, self._on_list, 1)
        machine.hook(ROOM_LEVEL_ID, self._on_level, 1)
        machine.hook(DEN_BEAMS, self._on_beams, 1)

    def reset(self, head, levels):
        self.calls = []
        self.head = head
        self.levels = levels

    def _on_list(self, e):
        self.calls.append(("room_list", e.arg(0)))
        return self.head

    def _on_level(self, e):
        room = e.arg(0)
        self.calls.append(("level_id", room))
        return self.levels[room]

    def _on_beams(self, e):
        self.calls.append(("den_beams", e.arg(0)))
        return 0


def run_case(machine, case):
    rooms = [machine.alloc(0x80) for _ in case["levels"]]
    levels = {}
    for i, room in enumerate(rooms):
        nxt = rooms[i + 1] if i + 1 < len(rooms) else 0
        machine.w32(room + NEXT_OFF, nxt)
        levels[room] = case["levels"][i]
    machine.w32(ACT_PTR, case["act"])
    head = rooms[0] if rooms else 0
    rig = getattr(machine, "_oracle_rig", None)
    if rig is None:
        rig = Rig(machine, head, levels)
        machine._oracle_rig = rig
    else:
        rig.reset(head, levels)
    machine.call(FUNC, limit=LIMIT, require_return=True)
    index = {room: ("room", i) for i, room in enumerate(rooms)}
    calls = [(kind, index.get(arg, arg) if kind != "room_list" else arg) for kind, arg in rig.calls]
    return calls


def model(case, level_test=DEN_LEVEL, call_beams=True, query=True):
    calls = [("room_list", case["act"])]
    n = len(case["levels"])
    i = 0
    while i < n:
        if query:
            calls.append(("level_id", ("room", i)))
        if call_beams and case["levels"][i] == level_test:
            calls.append(("den_beams", ("room", i)))
        i += 1
    return calls


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "level_7":
        return model(case, level_test=7)
    if name == "no_beams":
        return model(case, call_beams=False)
    if name == "beams_for_each_room":
        calls = [("room_list", case["act"])]
        for i in range(len(case["levels"])):
            calls.append(("level_id", ("room", i)))
            calls.append(("den_beams", ("room", i)))
        return calls
    if name == "first_room_only":
        full = model(case)
        out = []
        seen = 0
        for c in full:
            if c[0] == "level_id":
                seen += 1
            if seen <= 1:
                out.append(c)
        return out
    if name == "wrong_act":
        calls = model(case)
        calls[0] = ("room_list", 0)
        return calls
    raise ValueError(name)


MUTATIONS = {
    "level_7": "beams spawned for level id 7 instead of 8",
    "no_beams": "FUN_0046af70 is not called",
    "beams_for_each_room": "level id 8 test skipped",
    "first_room_only": "next pointer at +0x7c not followed",
    "wrong_act": "DAT_007a0634 not passed to FUN_0061a180",
}

FIXED_CASES = [
    {"act": 0x0A000000, "levels": []},
    {"act": 0x0A001000, "levels": [8]},
    {"act": 0x0A002000, "levels": [1]},
    {"act": 0x0A003000, "levels": [8, 3, 8, 7, 8]},
    {"act": 0x0A004000, "levels": [2, 4, 6]},
]


def make_case(rng):
    n = rng.randrange(0, 7)
    return {"act": rng.randrange(1 << 32), "levels": [rng.choice([8, 8, 1, 7, 9, 0]) for _ in range(n)]}


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", default=os.environ.get("D2_GAME_EXE", ""))
    ap.add_argument("--count", type=int, default=30)
    ap.add_argument("--seed", type=int, default=517)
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
    print(f"PASS: den_beams_walk ({len(cases)} cases, {len(MUTATIONS)} mutants)")


if __name__ == "__main__":
    main()
