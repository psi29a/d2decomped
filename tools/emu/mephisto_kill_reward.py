# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_005bc140 (mephisto_kill_reward) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python mephisto_kill_reward.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_005bc140

FUN_005bc140 (0x005bc140..0x005bc18a, 75 bytes) takes the quest bits in ESI
and two stack words (ret 8): the player unit and the player to reward. It
sets quest bits FUN_0065c360(ESI, 0x16, 0xd), (ESI, 0x16, 0) and
(ESI, 0x16, 0xb), then FUN_005531c0(reward, 0x6e2f7c, 0xcc) gives the reward
record, and FUN_00538680(record, 3, difficulty byte at player +0x6d) raises
its progression.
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
SEED = 584
NAME = "mephisto_kill_reward"

FUNC = 0x005BC140
BIT_SET = 0x0065C360
REWARD_RECORD = 0x005531C0
PROGRESSION = 0x00538680


class Rig:
    def __init__(self, machine):
        self.calls = []
        self.bits = machine.alloc(0x10)
        self.player = 0
        self.reward = 0
        self.record = machine.alloc(0x10)
        machine.hook(BIT_SET, self._bit, 3)
        machine.hook(REWARD_RECORD, self._record, 1)
        machine.hook(PROGRESSION, self._prog, 1)

    def _bit(self, e):
        self.calls.append(("bit_set", e.arg(0) == self.bits, e.arg(1), e.arg(2)))
        return 0

    def _record(self, e):
        self.calls.append(("record", e.mu.reg_read(UC_X86_REG_ECX) == self.reward,
                           e.mu.reg_read(UC_X86_REG_EDX) == 0x6E2F7C, e.arg(0)))
        return self.record

    def _prog(self, e):
        self.calls.append(("progression", e.mu.reg_read(UC_X86_REG_ECX) == self.record,
                           e.mu.reg_read(UC_X86_REG_EDX), e.arg(0)))
        return 0


RIG = None


def setup(machine):
    global RIG
    RIG = Rig(machine)


def run_case(machine, case):
    rig = RIG
    rig.calls = []
    rig.player = machine.alloc(0x80)
    rig.reward = machine.alloc(0x20)
    machine.mu.mem_write(rig.player + 0x6D, bytes([case["diff"]]))
    machine.call(FUNC, rig.player, rig.reward, regs={"esi": rig.bits}, limit=LIMIT, require_return=True)
    return rig.calls


def model(case, quest=0x16, bits=(0xD, 0, 0xB), amount=3, line=0xCC, use_reward=True):
    calls = [("bit_set", True, quest, b) for b in bits]
    diff = case["diff"]
    calls.append(("record", use_reward, True, line))
    calls.append(("progression", True, amount, diff))
    return calls


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "quest_15":
        return model(case, quest=0x15)
    if name == "bit_0c":
        return model(case, bits=(0xC, 0, 0xB))
    if name == "amount_4":
        return model(case, amount=4)
    if name == "line_cb":
        return model(case, line=0xCB)
    if name == "player_rewarded":
        return model(case, use_reward=False)
    raise ValueError(name)


MUTATIONS = {
    "quest_15": "quest word 0x15 written instead of 0x16",
    "bit_0c": "bit 0xc set instead of 0xd",
    "amount_4": "progression raised by 4 instead of 3",
    "line_cb": "line 0xcb passed instead of 0xcc",
    "player_rewarded": "record looked up for the player instead of the reward target",
}

FIXED_CASES = [{"diff": 0}, {"diff": 1}, {"diff": 2}, {"diff": 0xFF}]


def make_case(rng):
    return {"diff": rng.randrange(0, 3)}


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
            if not any(mutated_predict(mname, c) != a for c, a in zip(cases, results, strict=True)):
                fails.append(f"mutant escaped: {mname} ({desc})")

    if fails:
        for line in fails:
            print("FAIL:", line)
        raise SystemExit(1)
    print(f"PASS: {NAME} ({len(cases)} cases, {len(MUTATIONS)} mutants)")


if __name__ == "__main__":
    main()
