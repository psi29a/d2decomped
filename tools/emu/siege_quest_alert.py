# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_005874e0 (siege_quest_alert) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python siege_quest_alert.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_005874e0

FUN_005874e0 (0x005874e0..0x00587559, 122 bytes) is the siege quest's "!"
check: fastcall quest record ECX, NPC class EDX, three stack words (ret
0xc); the player's quest bits are the second stack word [ebp+0xc]. It
answers 1 in AL only for Larzuk (class 0x1ff) when quest bit
FUN_0065c310(bits, record +0xe0, 1) is set and bit 5 is clear, or when the
record is open (byte +9 != 0) and in state 1 (+0xc) with bits 0 and 1 both
clear. Otherwise it answers 0.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
LIMIT = 4000
SEED = 686
NAME = "siege_quest_alert"

FUNC = 0x005874E0
QUEST_BIT = 0x0065C310
NPC = 0x1FF

STATE = {}
CALLS = []


def on_bit(e):
    bit = e.arg(2)
    CALLS.append((e.arg(0) == STATE["bits"], e.arg(1), bit))
    return 1 if bit in STATE["set_bits"] else 0


def setup(machine):
    machine.hook(QUEST_BIT, on_bit, 3)


def run_case(machine, case):
    CALLS.clear()
    record = machine.alloc(0x100)
    bits = machine.alloc(0x20)
    machine.w32(record + 0xE0, case["quest"])
    machine.mu.mem_write(record + 9, bytes([case["open"]]))
    machine.mu.mem_write(record + 0xC, bytes([case["state"]]))
    STATE.update(bits=bits, set_bits=case["set_bits"])
    answer = machine.call(FUNC, 0x1111, bits, 0x2222, ecx=record, edx=case["npc"], limit=LIMIT,
                          require_return=True)
    return answer & 0xFF, list(CALLS)


def model(case, npc=NPC, reward_bit=5, done_bit=0):
    calls = []
    if case["npc"] != npc:
        return 0, calls
    quest = case["quest"]
    bits = case["set_bits"]
    calls.append((True, quest, 1))
    if 1 in bits:
        calls.append((True, quest, reward_bit))
        if reward_bit not in bits:
            return 1, calls
    elif case["open"] != 0 and case["state"] == 1:
        calls.append((True, quest, done_bit))
        if done_bit not in bits:
            calls.append((True, quest, 1))
            if 1 not in bits:
                return 1, calls
    return 0, calls


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "npc_plus_1":
        return model(case, npc=NPC + 1)
    if name == "reward_bit_4":
        return model(case, reward_bit=4)
    if name == "done_bit_2":
        return model(case, done_bit=2)
    if name == "reward_without_bit_1":
        altered = dict(case)
        altered["set_bits"] = sorted(set(case["set_bits"]) | {1})
        return model(altered)
    raise ValueError(name)


MUTATIONS = {
    "npc_plus_1": "next NPC class accepted",
    "reward_bit_4": "quest bit 4 tested instead of bit 5",
    "done_bit_2": "quest bit 2 tested instead of bit 0",
    "reward_without_bit_1": "reward branch taken without bit 1",
}

FIXED_CASES = [
    {"npc": NPC + 1, "quest": 3, "open": 1, "state": 1, "set_bits": [1]},
    {"npc": NPC, "quest": 3, "open": 0, "state": 0, "set_bits": [1]},
    {"npc": NPC, "quest": 3, "open": 0, "state": 0, "set_bits": [1, 5]},
    {"npc": NPC, "quest": 3, "open": 1, "state": 1, "set_bits": []},
    {"npc": NPC, "quest": 3, "open": 1, "state": 1, "set_bits": [0]},
    {"npc": NPC, "quest": 3, "open": 0, "state": 1, "set_bits": []},
    {"npc": NPC, "quest": 3, "open": 1, "state": 2, "set_bits": []},
    {"npc": NPC, "quest": 7, "open": 2, "state": 1, "set_bits": [2]},
    {"npc": NPC, "quest": 7, "open": 1, "state": 1, "set_bits": [4]},
    {"npc": NPC, "quest": 7, "open": 1, "state": 1, "set_bits": [1, 4]},
]


def make_case(rng):
    return {"npc": rng.choice([NPC, NPC, NPC, NPC + 1]), "quest": rng.choice([3, 7]),
            "open": rng.choice([0, 1, 2]), "state": rng.choice([0, 1, 1, 2]),
            "set_bits": rng.sample([0, 1, 2, 4, 5], rng.randrange(0, 3))}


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
