# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0058dc60 (a5q6_party_bits) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python a5q6_party_bits.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_0058dc60

FUN_0058dc60 (0x0058dc60..0x0058dcea, 141 bytes) shares the act 5 quest 6
bits, fastcall ECX game, EDX player, one stack word (ret 4). It takes the
player's quest bits (FUN_006221a0) and the quest 0x28 bits of the game's
difficulty (game +0x6d). When bit 0 or bit 1 of quest 0x28 is 1 it
returns. It returns when the player's room (FUN_00620bb0) is null, the
room's level (FUN_0061a1b0) is 0, or the level's act (FUN_006427f0) is not
4. Otherwise it sets bits 0 and 0xd of quest 0x28 (FUN_0065c360) and calls
FUN_00538680(FUN_005531c0(player, EDX 0x6e1af0, 0x180), EDX 5,
difficulty). The callees are stubbed and recorded.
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
SEED = 724
NAME = "a5q6_party_bits"

FUNC = 0x0058DC60
QUEST_BITS = 0x006221A0
QUEST_BIT = 0x0065C310
UNIT_ROOM = 0x00620BB0
ROOM_LEVEL = 0x0061A1B0
LEVEL_ACT = 0x006427F0
SET_BIT = 0x0065C360
PARTY = 0x005531C0
NOTIFY = 0x00538680


class Rig:
    def __init__(self, machine):
        self.machine = machine
        self.case = None
        self.calls = []
        self.game = machine.alloc(0x80)
        self.player = machine.alloc(0x20)
        self.bits = machine.alloc(0x40)
        self.quests = [machine.alloc(0x20) for _ in range(3)]
        for d in range(3):
            machine.w32(self.bits + 0x10 + 4 * d, self.quests[d])
        self.room = machine.alloc(0x20)
        self.party = machine.alloc(0x20)
        machine.hook(QUEST_BITS, self._bits, 1)
        machine.hook(QUEST_BIT, self._bit, 3)
        machine.hook(UNIT_ROOM, self._room, 1)
        machine.hook(ROOM_LEVEL, self._level, 1)
        machine.hook(LEVEL_ACT, self._act, 1)
        machine.hook(SET_BIT, self._set, 3)
        machine.hook(PARTY, self._party, 1)
        machine.hook(NOTIFY, self._notify, 1)

    def reset(self, case):
        self.case = case
        self.calls = []

    def _bits(self, e):
        self.calls.append(("bits", e.arg(0) == self.player))
        return self.bits

    def _bit(self, e):
        self.calls.append(("bit", e.arg(0) == self.quests[self.case["diff"]], e.arg(1), e.arg(2)))
        return self.case["bits"].get(str(e.arg(2)), 0) if e.arg(1) == 0x28 else 0

    def _room(self, e):
        self.calls.append(("room", e.arg(0) == self.player))
        return self.room if self.case["room"] else 0

    def _level(self, e):
        self.calls.append(("level", e.arg(0) == self.room))
        return self.case["level"]

    def _act(self, e):
        self.calls.append(("act", e.arg(0) == self.case["level"]))
        return self.case["act"]

    def _set(self, e):
        self.calls.append(("set", e.arg(0) == self.quests[self.case["diff"]], e.arg(1), e.arg(2)))
        return 0

    def _party(self, e):
        self.calls.append(("party", e.mu.reg_read(UC_X86_REG_ECX) == self.player,
                           e.mu.reg_read(UC_X86_REG_EDX), e.arg(0)))
        return self.party

    def _notify(self, e):
        self.calls.append(("notify", e.mu.reg_read(UC_X86_REG_ECX) == self.party,
                           e.mu.reg_read(UC_X86_REG_EDX), e.arg(0)))
        return 0


RIG = None


def setup(machine):
    global RIG
    RIG = Rig(machine)


def run_case(machine, case):
    rig = RIG
    rig.reset(case)
    machine.mu.mem_write(rig.game + 0x6D, bytes([case["diff"]]))
    machine.call(FUNC, 0x3333, ecx=rig.game, edx=rig.player, limit=LIMIT, require_return=True)
    return list(rig.calls)


def model(case, act=4, second_set=0xD):
    calls = [("bits", True)]
    calls.append(("bit", True, 0x28, 0))
    if case["bits"].get("0", 0) != 1:
        calls.append(("bit", True, 0x28, 1))
        if case["bits"].get("1", 0) == 1:
            return calls
    else:
        return calls
    calls.append(("room", True))
    if not case["room"]:
        return calls
    calls.append(("level", True))
    if case["level"] == 0:
        return calls
    calls.append(("act", True))
    if case["act"] != act:
        return calls
    calls.append(("set", True, 0x28, 0))
    calls.append(("set", True, 0x28, second_set))
    calls.append(("party", True, 0x6E1AF0, 0x180))
    calls.append(("notify", True, 5, case["diff"]))
    return calls


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "act_3":
        return model(case, act=3)
    if name == "second_set_0xc":
        return model(case, second_set=0xC)
    if name == "bit1_ignored":
        return model(dict(case, bits=dict(case["bits"], **{"1": 0})))
    if name == "done_value_ignored":
        alt = dict(case, bits={k: (2 if v == 1 else v) for k, v in case["bits"].items()})
        return model(alt)
    raise ValueError(name)


MUTATIONS = {
    "act_3": "act 3 accepted instead of act 4",
    "second_set_0xc": "bit 0xc set instead of bit 0xd",
    "bit1_ignored": "quest 0x28 bit 1 ignored",
    "done_value_ignored": "done bits compared with zero instead of 1",
}

FIXED_CASES = [
    {"diff": 0, "bits": {}, "room": True, "level": 5, "act": 4},
    {"diff": 1, "bits": {"0": 1}, "room": True, "level": 5, "act": 4},
    {"diff": 2, "bits": {"1": 1}, "room": True, "level": 5, "act": 4},
    {"diff": 0, "bits": {"0": 2, "1": 2}, "room": True, "level": 5, "act": 4},
    {"diff": 0, "bits": {}, "room": False, "level": 5, "act": 4},
    {"diff": 0, "bits": {}, "room": True, "level": 0, "act": 4},
    {"diff": 1, "bits": {}, "room": True, "level": 5, "act": 3},
    {"diff": 2, "bits": {}, "room": True, "level": 7, "act": 5},
]


def make_case(rng):
    return {"diff": rng.randrange(3), "bits": {"0": rng.choice([0, 0, 1, 2]), "1": rng.choice([0, 0, 1, 2])},
            "room": rng.random() < 0.85, "level": rng.choice([0, 5, 7]), "act": rng.choice([3, 4, 4, 5])}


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
