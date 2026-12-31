# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0058c210 (ancients_mark_steps) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python ancients_mark_steps.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_0058c210

FUN_0058c210 (0x0058c210..0x0058c28e, 127 bytes) marks the Ancients quest
steps for a player: fastcall game ECX, player EDX, one stack word (ret 4).
It answers 0. It takes the player's quest bits (FUN_006221a0(player),
difficulty byte game +0x6d, bits at +0x10 + 4 * difficulty) and returns
when bit 0 of quest 0x27 is set, or when the player's level
(FUN_006253b0(player, 0xc, 0)) is below (difficulty + 1) * 20. Otherwise it
takes record 0x23 (FUN_00543640) and, when it exists, sets bit 2 of quest
0x27 if its state byte +0xc is 2, or bit 3 if it is 3 (FUN_0065c360).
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
SEED = 695
NAME = "ancients_mark_steps"

FUNC = 0x0058C210
QUEST_BITS = 0x006221A0
TEST_BIT = 0x0065C310
GET_STAT = 0x006253B0
GET_RECORD = 0x00543640
SET_BIT = 0x0065C360

STATE = {}
CALLS = []


def on_bits(e):
    CALLS.append(("bits", e.arg(0) == STATE["player"]))
    return STATE["table"]


def on_test(e):
    CALLS.append(("test", e.arg(0) == STATE["bits"], e.arg(1), e.arg(2)))
    return STATE["done"]


def on_stat(e):
    CALLS.append(("level", e.arg(0) == STATE["player"], e.arg(1), e.arg(2)))
    return STATE["level"]


def on_get(e):
    CALLS.append(("get", e.mu.reg_read(UC_X86_REG_ECX) == STATE["game"], e.mu.reg_read(UC_X86_REG_EDX)))
    return STATE["record"]


def on_set(e):
    CALLS.append(("set", e.arg(0) == STATE["bits"], e.arg(1), e.arg(2)))
    return 0


def setup(machine):
    machine.hook(QUEST_BITS, on_bits, 1)
    machine.hook(TEST_BIT, on_test, 3)
    machine.hook(GET_STAT, on_stat, 3)
    machine.hook(GET_RECORD, on_get, 0)
    machine.hook(SET_BIT, on_set, 3)


def run_case(machine, case):
    CALLS.clear()
    game = machine.alloc(0x80)
    player = machine.alloc(0x20)
    table = machine.alloc(0x40)
    bits = [machine.alloc(0x10) for _ in range(3)]
    record = machine.alloc(0x20) if case["record"] else 0
    machine.mu.mem_write(game + 0x6D, bytes([case["diff"]]))
    for i, b in enumerate(bits):
        machine.w32(table + 0x10 + 4 * i, b)
    if record:
        machine.mu.mem_write(record + 0xC, bytes([case["state"]]))
    STATE.update(game=game, player=player, table=table, bits=bits[case["diff"]], record=record,
                 done=case["done"], level=case["level"])
    answer = machine.call(FUNC, 0, ecx=game, edx=player, limit=LIMIT, require_return=True)
    return answer, list(CALLS)


def model(case, quest=0x23, per_diff=20, states=(2, 3)):
    calls = [("bits", True), ("test", True, 0x27, 0)]
    if case["done"] == 1:
        return 0, calls
    calls.append(("level", True, 0xC, 0))
    if case["level"] < (case["diff"] + 1) * per_diff:
        return 0, calls
    calls.append(("get", True, quest))
    if not case["record"]:
        return 0, calls
    if case["state"] == states[0]:
        calls.append(("set", True, 0x27, 2))
    elif case["state"] == states[1]:
        calls.append(("set", True, 0x27, 3))
    return 0, calls


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "quest_0x24":
        return model(case, quest=0x24)
    if name == "per_diff_10":
        return model(case, per_diff=10)
    if name == "states_3_4":
        return model(case, states=(3, 4))
    if name == "level_equal_rejected":
        altered = dict(case)
        if case["level"] == (case["diff"] + 1) * 20:
            altered["level"] = case["level"] - 1
        return model(altered)
    raise ValueError(name)


MUTATIONS = {
    "quest_0x24": "record 0x24 looked up instead of 0x23",
    "per_diff_10": "level threshold (difficulty + 1) * 10",
    "states_3_4": "states 3 and 4 marked instead of 2 and 3",
    "level_equal_rejected": "level exactly at the threshold rejected",
}

FIXED_CASES = [
    {"diff": 0, "done": 1, "level": 99, "record": True, "state": 2},
    {"diff": 0, "done": 0, "level": 19, "record": True, "state": 2},
    {"diff": 0, "done": 0, "level": 20, "record": True, "state": 2},
    {"diff": 1, "done": 0, "level": 40, "record": True, "state": 3},
    {"diff": 1, "done": 0, "level": 39, "record": True, "state": 3},
    {"diff": 2, "done": 0, "level": 60, "record": True, "state": 4},
    {"diff": 2, "done": 0, "level": 59, "record": True, "state": 2},
    {"diff": 0, "done": 0, "level": 30, "record": False, "state": 2},
    {"diff": 0, "done": 2, "level": 30, "record": True, "state": 3},
    {"diff": 1, "done": 0, "level": 25, "record": True, "state": 2},
]


def make_case(rng):
    diff = rng.randrange(3)
    return {"diff": diff, "done": rng.choice([0, 0, 0, 1, 2]),
            "level": rng.choice([(diff + 1) * 20, (diff + 1) * 20 - 1, rng.randrange(0, 100)]),
            "record": rng.random() < 0.85, "state": rng.choice([1, 2, 3, 4])}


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
