# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00591c30 (charsi_tools_alert) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python charsi_tools_alert.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_00591c30

FUN_00591c30 (0x00591c30..0x00591c9f, 112 bytes) is the Tools quest balloon
over Charsi. Fastcall with the quest record in ECX and the NPC class in
EDX, plus three stack words (ret 0xc): the player and, second, the quest
bits. It answers 0 unless the class is 0x9a and quest bit
FUN_0065c310(bits, 3, 0) is not 1. It answers 1 when the record state +0xc
is 1 and FUN_0065c310(bits, 3, 1) is 0. Otherwise, when the player's stat
FUN_006253b0(player, 0xc, 0) is at least 8 and FUN_00558110(game, player,
0x206d6468) finds the item, with game = FUN_00554010(player), it answers
1; else 0. The callees are stubbed and recorded.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
LIMIT = 4000
SEED = 668
NAME = "charsi_tools_alert"

FUNC = 0x00591C30
QUEST_BIT = 0x0065C310
GET_STAT = 0x006253B0
UNIT_GAME = 0x00554010
FIND_ITEM = 0x00558110
NPC = 0x9A

RIG = None


class Rig:
    def __init__(self, machine):
        self.case = None
        self.player = 0
        self.bits = 0
        self.game = 0
        self.calls = []
        machine.hook(QUEST_BIT, self._bit, 3)
        machine.hook(GET_STAT, self._stat, 3)
        machine.hook(UNIT_GAME, self._game, 0)
        machine.hook(FIND_ITEM, self._item, 1)

    def _bit(self, e):
        bit = e.arg(2)
        self.calls.append(("bit", e.arg(0) == self.bits, e.arg(1), bit))
        return 1 if bit in self.case["set_bits"] else 0

    def _stat(self, e):
        self.calls.append(("stat", e.arg(0) == self.player, e.arg(1), e.arg(2)))
        return self.case["clvl"] & 0xFFFFFFFF

    def _game(self, e):
        self.calls.append(("game", e.mu.reg_read(emu.UC_X86_REG_ECX) == self.player))
        return self.game

    def _item(self, e):
        self.calls.append(("item", e.mu.reg_read(emu.UC_X86_REG_ECX) == self.game,
                           e.mu.reg_read(emu.UC_X86_REG_EDX) == self.player, e.arg(0)))
        return self.case["item"]


def setup(machine):
    global RIG
    RIG = Rig(machine)


def run_case(machine, case):
    rig = RIG
    rig.case = case
    rig.calls = []
    record = machine.alloc(0x40)
    rig.player = machine.alloc(0x100)
    rig.bits = machine.alloc(0x20)
    rig.game = machine.alloc(0x40)
    machine.mu.mem_write(record + 0xC, bytes([case["state"]]))
    ret = machine.call(FUNC, rig.player, rig.bits, 0x3333, ecx=record, edx=case["npc"],
                       limit=LIMIT, require_return=True)
    return ret & 0xFF, rig.calls


def model(case, npc=NPC, quest=3, level=8):
    calls = []
    if case["npc"] != npc:
        return 0, calls
    calls.append(("bit", True, quest, 0))
    if 0 in case["set_bits"]:
        return 0, calls
    if case["state"] == 1:
        calls.append(("bit", True, quest, 1))
        if 1 not in case["set_bits"]:
            return 1, calls
    calls.append(("stat", True, 0xC, 0))
    clvl = case["clvl"]
    if clvl >= 0x80000000:
        clvl -= 1 << 32
    if clvl < level:
        return 0, calls
    calls.append(("game", True))
    calls.append(("item", True, True, 0x206D6468))
    if case["item"] != 0:
        return 1, calls
    return 0, calls


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "npc_9b":
        return model(case, npc=0x9B)
    if name == "quest_2":
        return model(case, quest=2)
    if name == "level_7":
        return model(case, level=7)
    if name == "state_ignored":
        altered = dict(case)
        altered["state"] = 1
        return model(altered)
    raise ValueError(name)


MUTATIONS = {
    "npc_9b": "NPC class 0x9b accepted",
    "quest_2": "quest 2 bits tested",
    "level_7": "level threshold 7",
    "state_ignored": "state 1 path taken in every state",
}

FIXED_CASES = [
    {"npc": NPC, "state": 1, "set_bits": [], "clvl": 1, "item": 0},
    {"npc": NPC + 1, "state": 1, "set_bits": [], "clvl": 9, "item": 1},
    {"npc": NPC, "state": 1, "set_bits": [0], "clvl": 9, "item": 1},
    {"npc": NPC, "state": 1, "set_bits": [1], "clvl": 8, "item": 1},
    {"npc": NPC, "state": 1, "set_bits": [1], "clvl": 7, "item": 1},
    {"npc": NPC, "state": 2, "set_bits": [], "clvl": 8, "item": 0},
    {"npc": NPC, "state": 2, "set_bits": [], "clvl": 9, "item": 1},
    {"npc": NPC, "state": 0, "set_bits": [1], "clvl": 20, "item": 0},
    {"npc": NPC, "state": 1, "set_bits": [1], "clvl": 0xFFFFFFFF, "item": 1},
]


def make_case(rng):
    return {"npc": rng.choice([NPC, NPC, NPC, NPC + 1, 0x99]), "state": rng.choice([0, 1, 1, 2]),
            "set_bits": rng.sample([0, 1, 2], rng.randrange(0, 3)),
            "clvl": rng.choice([0, 7, 8, 9, 20, 0xFFFFFFFF]), "item": rng.choice([0, 1])}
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
