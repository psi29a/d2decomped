# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_005b6f20 (hratli_greet) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python hratli_greet.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_005b6f20

FUN_005b6f20 (0x005b6f20..0x005b6f8f, 112 bytes) is Hratli's greeting.
Fastcall with the game in ECX and the event in EDX. It returns unless the
event's NPC [event+8] is non-null and that NPC's class +4 is 0xfd. It
reads the player's quest flags FUN_006221a0(player) at difficulty
[game+0x6d], flags + 0x10 + 4 * difficulty, and returns when
FUN_0065c310(flags, 0x10, 0) is nonzero. Otherwise it calls
FUN_00543790(game, [event+0x14], 0xfd, 1) when the player is non-null and
the player's class +4 is 1 (sorceress), and FUN_00543790(game,
[event+0x14], 0xfd, 0) otherwise. The callees are stubbed and recorded.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
LIMIT = 4000
SEED = 669
NAME = "hratli_greet"

FUNC = 0x005B6F20
PLAYER_DATA = 0x006221A0
QUEST_BIT = 0x0065C310
TALK = 0x00543790
HRATLI = 0xFD

RIG = None


class Rig:
    def __init__(self, machine):
        self.case = None
        self.game = 0
        self.player = 0
        self.data = 0
        self.flags = 0
        self.calls = []
        machine.hook(PLAYER_DATA, self._data, 1)
        machine.hook(QUEST_BIT, self._bit, 3)
        machine.hook(TALK, self._talk, 2)

    def _data(self, e):
        self.calls.append(("data", e.arg(0) == self.player))
        return self.data

    def _bit(self, e):
        self.calls.append(("bit", e.arg(0) == self.flags, e.arg(1), e.arg(2)))
        return self.case["bit"]

    def _talk(self, e):
        self.calls.append(("talk", e.mu.reg_read(emu.UC_X86_REG_ECX) == self.game,
                           e.mu.reg_read(emu.UC_X86_REG_EDX), e.arg(0), e.arg(1)))
        return 0


def setup(machine):
    global RIG
    RIG = Rig(machine)


def run_case(machine, case):
    rig = RIG
    rig.case = case
    rig.calls = []
    game = machine.alloc(0x100)
    rig.game = game
    machine.mu.mem_write(game + 0x6D, bytes([case["diff"]]))
    npc = machine.alloc(0x20) if case["npc"] else 0
    if npc:
        machine.w32(npc + 4, case["npc_cls"])
    player = machine.alloc(0x20) if case["player"] else 0
    rig.player = player
    if player:
        machine.w32(player + 4, case["pcls"])
    rig.data = machine.alloc(0x40)
    rig.flags = machine.alloc(0x40)
    for d in range(3):
        machine.w32(rig.data + 0x10 + 4 * d, rig.flags if d == case["diff"] else 0)
    event = machine.alloc(0x20)
    machine.w32(event, game)
    machine.w32(event + 8, npc)
    machine.w32(event + 0xC, player)
    machine.w32(event + 0x14, case["arg"])
    machine.call(FUNC, ecx=game, edx=event, limit=LIMIT, require_return=True)
    return rig.calls


def model(case, hratli=HRATLI, sorceress=1):
    calls = []
    if not case["npc"] or case["npc_cls"] != hratli:
        return calls
    calls.append(("data", True))
    calls.append(("bit", True, 0x10, 0))
    if case["bit"] != 0:
        return calls
    sorc = case["player"] and case["pcls"] == sorceress
    calls.append(("talk", True, case["arg"], hratli, 1 if sorc else 0))
    return calls


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "npc_fc":
        return model(case, hratli=0xFC)
    if name == "class_2":
        return model(case, sorceress=2)
    if name == "bit_ignored":
        altered = dict(case)
        altered["bit"] = 0
        return model(altered)
    if name == "sorc_flag_0":
        out = model(case)
        return [c if c[0] != "talk" else c[:4] + (0,) for c in out]
    raise ValueError(name)


MUTATIONS = {
    "npc_fc": "NPC class 0xfc accepted",
    "class_2": "player class 2 treated as sorceress",
    "bit_ignored": "quest bit 0 of word 0x10 ignored",
    "sorc_flag_0": "sorceress greeting passed as 0",
}

FIXED_CASES = [
    {"npc": 1, "npc_cls": HRATLI, "player": 1, "pcls": 1, "diff": 0, "bit": 0, "arg": 0x77},
    {"npc": 0, "npc_cls": HRATLI, "player": 1, "pcls": 1, "diff": 0, "bit": 0, "arg": 0x77},
    {"npc": 1, "npc_cls": 0xFC, "player": 1, "pcls": 1, "diff": 0, "bit": 0, "arg": 0x77},
    {"npc": 1, "npc_cls": HRATLI, "player": 1, "pcls": 2, "diff": 1, "bit": 0, "arg": 0x78},
    {"npc": 1, "npc_cls": HRATLI, "player": 0, "pcls": 1, "diff": 2, "bit": 0, "arg": 0x79},
    {"npc": 1, "npc_cls": HRATLI, "player": 1, "pcls": 1, "diff": 2, "bit": 1, "arg": 0x79},
    {"npc": 1, "npc_cls": HRATLI, "player": 1, "pcls": 0, "diff": 1, "bit": 0, "arg": 0x7A},
]


def make_case(rng):
    return {"npc": rng.choice([1, 1, 1, 0]), "npc_cls": rng.choice([HRATLI, HRATLI, 0xFC, 0xFE]),
            "player": rng.choice([1, 1, 1, 0]), "pcls": rng.choice([0, 1, 2]),
            "diff": rng.randrange(0, 3), "bit": rng.choice([0, 0, 1]), "arg": rng.randrange(1 << 32)}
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
