# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_004ded20 (view_light_update) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python view_light_update.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_004ded20

FUN_004ded20 (0x004ded20..0x004dedac, 141 bytes) refreshes the environment
light, no argument. FUN_0061c0b0([0x7a0634], 0x7c8a6f, 0x7c8a6d, 0x7c8a6c)
writes the environment colour and FUN_0061c0e0([0x7a0634]) its intensity
into 0x7c8a6e. It takes the local player (FUN_00463dd0) and its room
(FUN_00620bb0); when either is null it stops. Otherwise FUN_00619d70(room,
&b0, &b1, &b2, &b3) reads the room light, and when any of b1, b2, b3 is
non-zero the room light replaces the environment: b0 to 0x7c8a6e, b1 to
0x7c8a6f, b2 to 0x7c8a6d, b3 to 0x7c8a6c. The callees are stubbed.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_EBP

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
LIMIT = 4000
SEED = 723
NAME = "view_light_update"

FUNC = 0x004DED20
ENV_COLOR = 0x0061C0B0
ENV_INTENSITY = 0x0061C0E0
LOCAL_PLAYER = 0x00463DD0
UNIT_ROOM = 0x00620BB0
ROOM_LIGHT = 0x00619D70
LEVEL = 0x007A0634
LIGHT = 0x007C8A6C


def frame_pointer(engine, value):
    offset = value - engine.mu.reg_read(UC_X86_REG_EBP)
    labels = {
        -0x4: "frame-0x4",
        -0x1: "frame-0x1",
        -0x3: "frame-0x3",
        -0x2: "frame-0x2",
    }
    return labels.get(offset, value)


class Rig:
    def __init__(self, machine):
        self.machine = machine
        self.case = None
        self.calls = []
        self.player = machine.alloc(0x20)
        self.room = machine.alloc(0x20)
        machine.hook(ENV_COLOR, self._color, 4)
        machine.hook(ENV_INTENSITY, self._intensity, 1)
        machine.hook(LOCAL_PLAYER, self._player, 0)
        machine.hook(UNIT_ROOM, self._room, 1)
        machine.hook(ROOM_LIGHT, self._light, 5)

    def reset(self, case):
        self.case = case
        self.calls = []

    def _color(self, e):
        self.calls.append(("color", e.arg(0), e.arg(1), e.arg(2), e.arg(3)))
        e.mu.mem_write(0x7C8A6F, bytes([self.case["env"][0]]))
        e.mu.mem_write(0x7C8A6D, bytes([self.case["env"][1]]))
        e.mu.mem_write(0x7C8A6C, bytes([self.case["env"][2]]))
        return 0

    def _intensity(self, e):
        self.calls.append(("intensity", e.arg(0)))
        return self.case["env"][3]

    def _player(self, e):
        self.calls.append(("player",))
        return self.player if self.case["player"] else 0

    def _room(self, e):
        self.calls.append(("room", e.arg(0) == self.player))
        return self.room if self.case["room"] else 0

    def _light(self, e):
        self.calls.append(("light", e.arg(0) == self.room,
                           *(frame_pointer(e, e.arg(i)) for i in range(1, 5))))
        for i in range(4):
            e.mu.mem_write(e.arg(1 + i), bytes([self.case["room_light"][i]]))
        return 0


RIG = None


def setup(machine):
    global RIG
    RIG = Rig(machine)


def run_case(machine, case):
    rig = RIG
    rig.reset(case)
    m = machine
    m.w32(LEVEL, case["level"])
    m.mu.mem_write(LIGHT, b"\xee\xee\xee\xee")
    m.call(FUNC, limit=LIMIT, require_return=True)
    return list(m.read(LIGHT, 4)), list(rig.calls)


def model(case, test_b0=False):
    calls = [("color", case["level"], 0x7C8A6F, 0x7C8A6D, 0x7C8A6C), ("intensity", case["level"]), ("player",)]
    light = [case["env"][2], case["env"][1], case["env"][3], case["env"][0]]
    if not case["player"]:
        return light, calls
    calls.append(("room", True))
    if not case["room"]:
        return light, calls
    calls.append(("light", True, "frame-0x4", "frame-0x1", "frame-0x3", "frame-0x2"))
    b0, b1, b2, b3 = case["room_light"]
    if b1 or b2 or b3 or (test_b0 and b0):
        light = [b3, b2, b0, b1]
    return light, calls


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "intensity_tests_b0":
        return model(case, test_b0=True)
    if name == "room_light_ignored":
        return model(dict(case, room_light=[0, 0, 0, 0]))
    if name == "null_room_ignored":
        return model(dict(case, room=True))
    if name == "colors_swapped":
        light, calls = model(case)
        return [light[1], light[0], light[2], light[3]], calls
    raise ValueError(name)


MUTATIONS = {
    "intensity_tests_b0": "room intensity b0 also triggers the override",
    "room_light_ignored": "room light never replaces the environment",
    "null_room_ignored": "null room still reads the room light",
    "colors_swapped": "0x7c8a6c and 0x7c8a6d swapped",
}

FIXED_CASES = [
    {"level": 0x1234, "env": [10, 20, 30, 40], "player": True, "room": True, "room_light": [1, 2, 3, 4]},
    {"level": 0x1234, "env": [10, 20, 30, 40], "player": True, "room": True, "room_light": [9, 0, 0, 0]},
    {"level": 0x1234, "env": [10, 20, 30, 40], "player": False, "room": True, "room_light": [1, 2, 3, 4]},
    {"level": 0x55, "env": [10, 20, 30, 40], "player": True, "room": False, "room_light": [1, 2, 3, 4]},
    {"level": 0x55, "env": [10, 20, 30, 40], "player": True, "room": True, "room_light": [0, 0, 0, 5]},
    {"level": 0x55, "env": [10, 20, 30, 40], "player": True, "room": True, "room_light": [0, 0, 6, 0]},
]


def make_case(rng):
    return {"level": rng.randrange(1 << 32), "env": [rng.randrange(256) for _ in range(4)],
            "player": rng.random() < 0.85, "room": rng.random() < 0.85,
            "room_light": [rng.choice([0, 0, rng.randrange(256)]) for _ in range(4)]}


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
