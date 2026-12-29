# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0044c750 (client_room_bring_up) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python client_room_bring_up.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_0044c750

FUN_0044c750 (0x0044c750..0x0044c78e, 63 bytes) takes no argument and
returns nothing meaningful. It asks FUN_0061a180 for the room list of the
client act pointer DAT_007a0634 and walks it through the next pointer at room
+0x7c. Each room whose flags at +0x34 have bit 0 clear gets, with ECX = room,
FUN_0046c460 (critter spawning), FUN_00466820 (preset unit chain spawn) and
FUN_0046be60 (den room beams check), and then bit 0 of room +0x34 is set.
Rooms that already have bit 0 are skipped.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
LIMIT = 8000

FUNC = 0x0044C750
ACT_PTR = 0x007A0634
ROOM_LIST = 0x0061A180
SPAWN = 0x0046C460
PRESETS = 0x00466820
BEAMS = 0x0046BE60


class Rig:
    def __init__(self, machine, head, ids):
        self.reset(head, ids)
        machine.hook(ROOM_LIST, self._on_list, 1)
        machine.hook(SPAWN, self._on_spawn, 0)
        machine.hook(PRESETS, self._on_presets, 0)
        machine.hook(BEAMS, self._on_beams, 0)

    def reset(self, head, ids):
        self.calls = []
        self.head = head
        self.ids = ids

    def _on_list(self, e):
        self.calls.append(("room_list", e.arg(0)))
        return self.head

    def _room(self, e):
        return self.ids.get(e.mu.reg_read(UC_X86_REG_ECX), "other")

    def _on_spawn(self, e):
        self.calls.append(("spawn", self._room(e)))
        return 0

    def _on_presets(self, e):
        self.calls.append(("presets", self._room(e)))
        return 0

    def _on_beams(self, e):
        self.calls.append(("beams", self._room(e)))
        return 0


def run_case(machine, case):
    rooms = [machine.alloc(0x80) for _ in case["flags"]]
    ids = {r: i for i, r in enumerate(rooms)}
    for i, r in enumerate(rooms):
        machine.w32(r + 0x34, case["flags"][i])
        machine.w32(r + 0x7C, rooms[i + 1] if i + 1 < len(rooms) else 0)
    machine.w32(ACT_PTR, case["act"])
    rig = getattr(machine, "_oracle_rig", None)
    if rig is None:
        rig = Rig(machine, rooms[0] if rooms else 0, ids)
        machine._oracle_rig = rig
    else:
        rig.reset(rooms[0] if rooms else 0, ids)
    machine.call(FUNC, limit=LIMIT, require_return=True)
    return rig.calls, [machine.r32(r + 0x34) for r in rooms]


def model(case, steps=("spawn", "presets", "beams"), mark=True, bit=1, first_only=False):
    calls = [("room_list", case["act"])]
    flags = []
    for i, f in enumerate(case["flags"]):
        if (f & bit) == 0 and not (first_only and i > 0):
            for s in steps:
                calls.append((s, i))
            flags.append(f | bit if mark else f)
        else:
            flags.append(f)
    return calls, flags


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "no_presets":
        return model(case, steps=("spawn", "beams"))
    if name == "no_mark":
        return model(case, mark=False)
    if name == "bit_1":
        return model(case, bit=2)
    if name == "first_only":
        return model(case, first_only=True)
    if name == "order":
        return model(case, steps=("presets", "spawn", "beams"))
    raise ValueError(name)


MUTATIONS = {
    "no_presets": "FUN_00466820 not called",
    "no_mark": "room +0x34 bit 0 not set afterwards",
    "bit_1": "bit 1 tested and set instead of bit 0",
    "first_only": "next room at +0x7c not followed",
    "order": "preset spawn before critter spawn",
}

FIXED_CASES = [
    {"act": 0x0A000000, "flags": []},
    {"act": 0x0A001000, "flags": [0]},
    {"act": 0x0A002000, "flags": [1]},
    {"act": 0x0A003000, "flags": [0, 1, 2, 3, 0x10]},
    {"act": 0x0A004000, "flags": [1, 1]},
    {"act": 0x0A005000, "flags": [2, 0]},
]


def make_case(rng):
    n = rng.randrange(0, 6)
    return {"act": rng.randrange(1 << 32), "flags": [rng.choice([0, 1, 2, 3, 0x10, 0x11]) for _ in range(n)]}

def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", default=os.environ.get("D2_GAME_EXE", ""))
    ap.add_argument("--count", type=int, default=30)
    ap.add_argument("--seed", type=int, default=552)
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
    print(f"PASS: client_room_bring_up ({len(cases)} cases, {len(MUTATIONS)} mutants)")


if __name__ == "__main__":
    main()
