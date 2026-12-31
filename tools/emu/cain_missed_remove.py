# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_005940a0 (cain_missed_remove) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python cain_missed_remove.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_005940a0

FUN_005940a0 (0x005940a0..0x005940cd, 50 bytes) removes a player from quest
4's missed list. ECX is the game and EDX the player. It calls FUN_00543640
with the game and EDX = 4, takes the quest record at [result+0x18], and
tail-jumps to FUN_00545240 with ECX = record + 0xb4 and EDX = 0xffffffff when
the player is null, otherwise EDX = the dword at player +0x0c. It returns
that call's EAX.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX
GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
LIMIT = 2000


FUNC = 0x005940A0
QUEST_FIND = 0x00543640
LIST_REMOVE = 0x00545240


class Rig:
    def __init__(self, machine, quest, ret_val):
        self.reset(quest, ret_val)
        machine.hook(QUEST_FIND, self._on_find, 0)
        machine.hook(LIST_REMOVE, self._on_remove, 0)

    def reset(self, quest, ret_val):
        self.calls = []
        self.quest = quest
        self.ret_val = ret_val

    def _on_find(self, e):
        self.calls.append(("find", e.mu.reg_read(UC_X86_REG_ECX), e.mu.reg_read(UC_X86_REG_EDX)))
        return self.quest

    def _on_remove(self, e):
        self.calls.append(("remove", e.mu.reg_read(UC_X86_REG_ECX), e.mu.reg_read(UC_X86_REG_EDX)))
        return self.ret_val


def run_case(machine, case):
    game = machine.alloc(0x40)
    quest = machine.alloc(0x20)
    rec = machine.alloc(0x100)
    machine.w32(quest + 0x18, rec)
    player = machine.alloc(0x20) if case["player"] else 0
    if player:
        machine.w32(player + 0x0C, case["pid"])
    rig = getattr(machine, "_oracle_rig", None)
    if rig is None:
        rig = Rig(machine, quest, case["ret_val"])
        machine._oracle_rig = rig
    else:
        rig.reset(quest, case["ret_val"])
    eax = machine.call(FUNC, ecx=game, edx=player, limit=LIMIT, require_return=True)
    calls = []
    for kind, a, b in rig.calls:
        if kind == "find":
            a = "game" if a == game else a
        else:
            a = "missed_list" if a == rec + 0xB4 else a
        calls.append((kind, a, b))
    return eax, calls


def model(case, qid=4, off=0xB4, null_id=0xFFFFFFFF, pid_off=True):
    calls = [("find", "game", qid)]
    if case["player"] == 0:
        pid = null_id
    else:
        pid = case["pid"] if pid_off else case["player"]
    calls.append(("remove", "missed_list" if off == 0xB4 else off, pid))
    return case["ret_val"], calls


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "quest_3":
        return model(case, qid=3)
    if name == "offset_b0":
        return model(case, off=0xB0)
    if name == "null_gives_zero":
        return model(case, null_id=0)
    if name == "player_pointer":
        return model(case, pid_off=False)
    if name == "wrong_return":
        ret, calls = model(case)
        return ret ^ 0xFFFFFFFF, calls
    raise ValueError(name)


MUTATIONS = {
    "quest_3": "FUN_00543640 asked for quest 3 instead of 4",
    "offset_b0": "list at record +0xb0 instead of +0xb4",
    "null_gives_zero": "null player passes 0 instead of 0xffffffff",
    "player_pointer": "player pointer passed instead of [player+0x0c]",
    "wrong_return": "FUN_00545240 result not returned",
}

FIXED_CASES = [
    {"player": 0, "pid": 0, "ret_val": 1},
    {"player": 1, "pid": 0x4242, "ret_val": 0},
    {"player": 1, "pid": 0xFFFFFFFF, "ret_val": 7},
]


def make_case(rng):
    return {"player": rng.choice([0, 1]), "pid": rng.randrange(1 << 31), "ret_val": rng.randrange(1 << 32)}


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", default=os.environ.get("D2_GAME_EXE", ""))
    ap.add_argument("--count", type=int, default=30)
    ap.add_argument("--seed", type=int, default=533)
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
    print(f"PASS: cain_missed_remove ({len(cases)} cases, {len(MUTATIONS)} mutants)")


if __name__ == "__main__":
    main()
