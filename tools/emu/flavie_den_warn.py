# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00596bc0 (flavie_den_warn) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python flavie_den_warn.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_00596bc0

FUN_00596bc0 (0x00596bc0..0x00596c3f, 128 bytes) is fastcall: ECX the
quest record, EDX the NPC class, and three stack words (RET 0xc) of which
only the first, the player, is read. It answers 1 in AL only when the NPC
is Flavie (0x10a), the Den record FUN_00543640(game, 1) is active (+9),
FUN_00544760(game, 1, 0xd) says the Den is not done, and none of the
player's quest bits 0, 13 and 1 of quest 1 (FUN_0065c310 on the player's
bit set FUN_006221a0(player), difficulty byte game +0x6d) is set.
Otherwise it answers 0.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
LIMIT = 20000
SEED = 698
NAME = "flavie_den_warn"

FUNC = 0x00596BC0
QUEST_RECORD = 0x00543640
QUEST_DONE = 0x00544760
PLAYER_BITS = 0x006221A0
QUEST_BIT = 0x0065C310


class Rig:
    def __init__(self, machine):
        self.machine = machine
        self.case = None
        self.calls = []
        self.game = machine.alloc(0x80)
        self.record = machine.alloc(0x20)
        self.den = machine.alloc(0x20)
        self.bits = machine.alloc(0x40)
        machine.hook(QUEST_RECORD, self._record, 0)
        machine.hook(QUEST_DONE, self._done, 1)
        machine.hook(PLAYER_BITS, self._bits, 1)
        machine.hook(QUEST_BIT, self._bit, 3)

    def _record(self, engine):
        self.calls.append(("record", engine.mu.reg_read(UC_X86_REG_ECX) == self.game,
                           engine.mu.reg_read(UC_X86_REG_EDX)))
        return 0 if self.case["den_null"] else self.den

    def _done(self, engine):
        self.calls.append(("done", engine.mu.reg_read(UC_X86_REG_ECX) == self.game,
                           engine.mu.reg_read(UC_X86_REG_EDX), engine.arg(0)))
        return self.case["done"]

    def _bits(self, engine):
        self.calls.append(("bits", engine.arg(0) == self.player))
        return self.bits

    def _bit(self, engine):
        key = f"{engine.arg(1)}:{engine.arg(2)}"
        want = self.machine.r32(self.bits + 0x10 + 4 * self.case["diff"])
        self.calls.append(("bit", engine.arg(0) == want, engine.arg(1), engine.arg(2)))
        return self.case["bits"].get(key, 0)


RIG = None


def setup(machine):
    global RIG
    RIG = Rig(machine)
    RIG.player = machine.alloc(0x10)


def run_case(machine, case):
    rig = RIG
    rig.case = case
    rig.calls = []
    machine.w32(rig.record + 4, rig.game)
    machine.mu.mem_write(rig.game + 0x6D, bytes([case["diff"]]))
    machine.mu.mem_write(rig.den + 9, bytes([case["active"]]))
    machine.w32(rig.bits + 0x10 + 4 * case["diff"], 0x51510000 + case["diff"])
    answer = machine.call(FUNC, rig.player, 0x1111, 0x2222, ecx=rig.record, edx=case["npc"],
                          limit=LIMIT, require_return=True)
    return answer & 0xFF, rig.calls


def model(case, npc=0x10A, last_bit=1):
    if case["npc"] != npc:
        return 0, []
    calls = [("record", True, 1)]
    if case["den_null"] or case["active"] == 0:
        return 0, calls
    calls.append(("done", True, 1, 0xD))
    if case["done"] != 0:
        return 0, calls
    calls.append(("bits", True))
    for bit in (0, 0xD, last_bit):
        calls.append(("bit", True, 1, bit))
        if case["bits"].get(f"1:{bit}", 0) != 0:
            return 0, calls
    return 1, calls


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "npc_is_0x10b":
        return model(case, npc=0x10B)
    if name == "last_bit_is_2":
        return model(case, last_bit=2)
    if name == "active_ignored":
        alt = dict(case, active=1, den_null=False)
        if case["npc"] == 0x10A:
            return model(alt)
        return model(case)
    if name == "done_inverted":
        alt = dict(case, done=0 if case["done"] else 1)
        return model(alt)
    raise ValueError(name)


MUTATIONS = {
    "npc_is_0x10b": "NPC 0x10b taken as Flavie",
    "last_bit_is_2": "quest 1 bit 2 tested instead of bit 1",
    "active_ignored": "inactive Den record still warns",
    "done_inverted": "Den done test inverted",
}

BASE = {"npc": 0x10A, "den_null": False, "active": 1, "done": 0, "diff": 0, "bits": {}}

FIXED_CASES = [
    dict(BASE),
    dict(BASE, npc=0x10B),
    dict(BASE, active=0),
    dict(BASE, active=2),
    dict(BASE, done=1),
    dict(BASE, bits={"1:0": 1}),
    dict(BASE, bits={"1:13": 1}),
    dict(BASE, bits={"1:1": 1}),
    dict(BASE, bits={"1:2": 1, "0:0": 1}),
    dict(BASE, diff=2),
]


def make_case(rng):
    keys = ["1:0", "1:13", "1:1", "1:2"]
    return {"npc": rng.choice([0x10A, 0x10A, 0x10A, 0x10B, 0x200]),
            "den_null": False,
            "active": rng.choice([0, 1, 1, 1, 2]),
            "done": rng.choice([0, 0, 0, 1]),
            "diff": rng.randrange(0, 3),
            "bits": {k: rng.choice([0, 0, 0, 1]) for k in keys}}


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
