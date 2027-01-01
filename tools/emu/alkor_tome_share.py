# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_005b74e0 (alkor_tome_share) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python alkor_tome_share.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_005b74e0

FUN_005b74e0 (0x005b74e0..0x005b7570, 145 bytes) shares the Alkor tome
hand-in, fastcall ECX game, EDX player, one stack word (ret 4), and
answers 0. It returns when the player's room (FUN_00620bb0) is null. It
takes the player's quest bits (FUN_006221a0) and the quest 0x11 bits of
the game's difficulty (game +0x6d). When bit 0 or bit 1 of quest 0x11 is
non-zero it returns. It returns when the room's level act (FUN_0061a1b0,
FUN_006427f0) is not 2. Otherwise it sets bits 0xd, 0 and 1 of quest 0x11
(FUN_0065c360) and calls FUN_005455b0(game, player). The callees are
stubbed and recorded.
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
SEED = 733
NAME = "alkor_tome_share"

FUNC = 0x005B74E0
UNIT_ROOM = 0x00620BB0
QUEST_BITS = 0x006221A0
QUEST_BIT = 0x0065C310
ROOM_LEVEL = 0x0061A1B0
LEVEL_ACT = 0x006427F0
SET_BIT = 0x0065C360
SHARE = 0x005455B0


class Rig:
    def __init__(self, machine):
        self.machine = machine
        self.case = None
        self.calls = []
        self.game = machine.alloc(0x80)
        self.player = machine.alloc(0x20)
        self.bits = machine.alloc(0x40)
        self.quests = [machine.alloc(0x20) for _ in range(3)]
        self.room = machine.alloc(0x20)
        for d in range(3):
            machine.w32(self.bits + 0x10 + 4 * d, self.quests[d])
        machine.hook(UNIT_ROOM, self._room, 1)
        machine.hook(QUEST_BITS, self._bits, 1)
        machine.hook(QUEST_BIT, self._bit, 3)
        machine.hook(ROOM_LEVEL, self._level, 1)
        machine.hook(LEVEL_ACT, self._act, 1)
        machine.hook(SET_BIT, self._set, 3)
        machine.hook(SHARE, self._share, 0)

    def reset(self, case):
        self.case = case
        self.calls = []

    def _room(self, e):
        self.calls.append(("room", e.arg(0) == self.player))
        return self.room if self.case["room"] else 0

    def _bits(self, e):
        self.calls.append(("bits", e.arg(0) == self.player))
        return self.bits

    def _bit(self, e):
        self.calls.append(("bit", e.arg(0) == self.quests[self.case["diff"]], e.arg(1), e.arg(2)))
        return self.case["bits"].get(str(e.arg(2)), 0) if e.arg(1) == 0x11 else 0

    def _level(self, e):
        self.calls.append(("level", e.arg(0) == self.room))
        return self.case["level"]

    def _act(self, e):
        self.calls.append(("act", e.arg(0) == self.case["level"]))
        return self.case["act"]

    def _set(self, e):
        self.calls.append(("set", e.arg(0) == self.quests[self.case["diff"]], e.arg(1), e.arg(2)))
        return 0

    def _share(self, e):
        self.calls.append(("share", e.mu.reg_read(UC_X86_REG_ECX) == self.game,
                           e.mu.reg_read(UC_X86_REG_EDX) == self.player))
        return 0


RIG = None


def setup(machine):
    global RIG
    RIG = Rig(machine)


def run_case(machine, case):
    rig = RIG
    rig.reset(case)
    machine.mu.mem_write(rig.game + 0x6D, bytes([case["diff"]]))
    answer = machine.call(FUNC, 0x3333, ecx=rig.game, edx=rig.player, limit=LIMIT, require_return=True)
    return answer, list(rig.calls)


def model(case, act=2, quest=0x11):
    calls = [("room", True)]
    if not case["room"]:
        return 0, calls
    calls.append(("bits", True))
    calls.append(("bit", True, quest, 0))
    if case["bits"].get("0", 0) != 0:
        return 0, calls
    calls.append(("bit", True, quest, 1))
    if case["bits"].get("1", 0) != 0:
        return 0, calls
    calls.append(("level", True))
    calls.append(("act", True))
    if case["act"] != act:
        return 0, calls
    for bit in (0xD, 0, 1):
        calls.append(("set", True, quest, bit))
    calls.append(("share", True, True))
    return 0, calls


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "act_3":
        return model(case, act=3)
    if name == "quest_0x12":
        return model(case, quest=0x12)
    if name == "done_bits_ignored":
        return model(dict(case, bits={}))
    if name == "share_skipped":
        answer, calls = model(case)
        return answer, [c for c in calls if c[0] != "share"]
    raise ValueError(name)


MUTATIONS = {
    "act_3": "act 3 accepted instead of act 2",
    "quest_0x12": "quest 0x12 bits used instead of quest 0x11",
    "done_bits_ignored": "quest 0x11 bits 0 and 1 ignored",
    "share_skipped": "FUN_005455b0 not called",
}

BASE = {"diff": 0, "room": True, "bits": {}, "level": 5, "act": 2}

FIXED_CASES = [
    dict(BASE),
    dict(BASE, room=False),
    dict(BASE, bits={"0": 1}),
    dict(BASE, bits={"1": 2}),
    dict(BASE, act=3),
    dict(BASE, act=1),
    dict(BASE, diff=2),
    dict(BASE, level=0, act=2),
]


def make_case(rng):
    return {"diff": rng.randrange(3), "room": rng.random() < 0.85,
            "bits": {"0": rng.choice([0, 0, 0, 1, 2]), "1": rng.choice([0, 0, 0, 1, 2])},
            "level": rng.choice([0, 5]), "act": rng.choice([1, 2, 2, 3])}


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
