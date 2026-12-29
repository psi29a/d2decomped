# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_004aa030 (skill_hotkey_press) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python skill_hotkey_press.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_004aa030

FUN_004aa030 (0x004aa030..0x004aa0b2, 131 bytes) takes the hotkey slot in
ECX and no stack word (plain RET). It does nothing when the slot's skill
0x7c06c8[slot] is -1 or FUN_004a9fc0 answers 0. Otherwise it takes the
client player FUN_00463dd0, stores the slot in DAT_007c0708, and sends
the skill through FUN_004786a0 (CL 0x3c, EDX the skill, with 0x80000000
added when 0x7c07b8[slot] is non-zero, stack word 0x7c0768[slot]). Then
FUN_00643bc0(player, skill, 0x7c0768[slot]) when 0x7c07b8[slot] is
non-zero, else FUN_00643c50 with the same arguments.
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
SEED = 704
NAME = "skill_hotkey_press"

FUNC = 0x004AA030
HOTKEY_READY = 0x004A9FC0
CLIENT_PLAYER = 0x00463DD0
SKILL_SEND = 0x004786A0
SKILL_USE_B = 0x00643BC0
SKILL_USE_C = 0x00643C50
SKILLS = 0x007C06C8
CURRENT = 0x007C0708
EXTRA = 0x007C0768
FLAGS = 0x007C07B8


class Rig:
    def __init__(self, machine):
        self.machine = machine
        self.case = None
        self.calls = []
        self.player = machine.alloc(0x40)
        machine.hook(HOTKEY_READY, self._ready, 0)
        machine.hook(CLIENT_PLAYER, self._player, 0)
        machine.hook(SKILL_SEND, self._send, 1)
        machine.hook(SKILL_USE_B, self._useb, 3)
        machine.hook(SKILL_USE_C, self._usec, 3)

    def _ready(self, engine):
        self.calls.append(("ready",))
        return self.case["ready"]

    def _player(self, engine):
        self.calls.append(("player",))
        return self.player

    def _send(self, engine):
        self.calls.append(("send", engine.mu.reg_read(UC_X86_REG_ECX) & 0xFF,
                           engine.mu.reg_read(UC_X86_REG_EDX), engine.arg(0)))
        return 0

    def _use(self, tag, engine):
        self.calls.append((tag, engine.arg(0) == self.player, engine.arg(1), engine.arg(2)))
        return 0x31 if tag == "useb" else 0x32

    def _useb(self, engine):
        return self._use("useb", engine)

    def _usec(self, engine):
        return self._use("usec", engine)


RIG = None


def setup(machine):
    global RIG
    RIG = Rig(machine)


def run_case(machine, case):
    rig = RIG
    rig.case = case
    rig.calls = []
    for i in range(8):
        machine.w32(SKILLS + 4 * i, 0xFFFFFFFF)
        machine.w32(EXTRA + 4 * i, 0)
        machine.w32(FLAGS + 4 * i, 0)
    slot = case["slot"]
    machine.w32(SKILLS + 4 * slot, case["skill"])
    machine.w32(EXTRA + 4 * slot, case["extra"])
    machine.w32(FLAGS + 4 * slot, case["flag"])
    machine.w32(CURRENT, 0x99)
    answer = machine.call(FUNC, ecx=slot, limit=LIMIT, require_return=True)
    return answer, rig.calls, machine.r32(CURRENT)


def model(case, high=0x80000000, op=0x3C):
    if case["skill"] == 0xFFFFFFFF:
        return 0, [], 0x99
    calls = [("ready",)]
    if case["ready"] == 0:
        return 0, calls, 0x99
    calls.append(("player",))
    skill = case["skill"] | (high if case["flag"] else 0)
    calls.append(("send", op, skill, case["extra"]))
    if case["flag"]:
        calls.append(("useb", True, case["skill"], case["extra"]))
        return 0x31, calls, case["slot"]
    calls.append(("usec", True, case["skill"], case["extra"]))
    return 0x32, calls, case["slot"]


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "high_bit_0x40000000":
        return model(case, high=0x40000000)
    if name == "op_0x3d":
        return model(case, op=0x3D)
    if name == "use_swapped":
        answer, calls, cur = model(case)
        calls = [({"useb": "usec", "usec": "useb"}.get(c[0], c[0]),) + tuple(c[1:]) for c in calls]
        if answer in (0x31, 0x32):
            answer = 0x63 - answer
        return answer, calls, cur
    if name == "current_not_stored":
        answer, calls, cur = model(case)
        return answer, calls, 0x99
    raise ValueError(name)


MUTATIONS = {
    "high_bit_0x40000000": "flag adds 0x40000000 to the sent skill",
    "op_0x3d": "send opcode 0x3d",
    "use_swapped": "FUN_00643bc0 and FUN_00643c50 swapped",
    "current_not_stored": "slot not stored in DAT_007c0708",
}

FIXED_CASES = [
    {"slot": 0, "skill": 5, "extra": 7, "flag": 0, "ready": 1},
    {"slot": 3, "skill": 5, "extra": 7, "flag": 1, "ready": 1},
    {"slot": 2, "skill": 0xFFFFFFFF, "extra": 7, "flag": 1, "ready": 1},
    {"slot": 1, "skill": 9, "extra": 0, "flag": 0, "ready": 0},
    {"slot": 7, "skill": 0, "extra": 0x1234, "flag": 2, "ready": 1},
]


def make_case(rng):
    return {"slot": rng.randrange(0, 8), "skill": rng.choice([0xFFFFFFFF, rng.randrange(0, 400)]),
            "extra": rng.randrange(0, 0x10000), "flag": rng.choice([0, 0, 1, 3]),
            "ready": rng.choice([0, 1, 1, 1])}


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
