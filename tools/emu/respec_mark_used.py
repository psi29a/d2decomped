# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0058fd50 (respec_mark_used) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python respec_mark_used.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_0058fd50

FUN_0058fd50 (0x0058fd50..0x0058fdcd, 126 bytes) marks Akara's respec used:
fastcall game ECX, player EDX. It takes the player's quest bits
(FUN_006221a0(player), difficulty byte game +0x6d, bits at +0x10 + 4 *
difficulty), sets bit 0 of quest 0x29 (FUN_0065c360) and clears bit 1
(FUN_0065c3a0). When bit 0xf of quest 0x29 (FUN_0065c310) is clear, it
clears record 0x1e byte +0xa (FUN_00543640) and calls FUN_00544070(game,
0x6e1b38, 0x6e1b54, 0xe5). The callees are stubbed and recorded.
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
SEED = 693
NAME = "respec_mark_used"

FUNC = 0x0058FD50
QUEST_BITS = 0x006221A0
SET_BIT = 0x0065C360
CLEAR_BIT = 0x0065C3A0
TEST_BIT = 0x0065C310
GET_RECORD = 0x00543640
NOTIFY = 0x00544070

STATE = {}
CALLS = []


def bits_ok(e, index):
    return e.arg(index) == STATE["bits"]


def on_bits(e):
    CALLS.append(("bits", e.arg(0) == STATE["player"]))
    return STATE["table"]


def on_set(e):
    CALLS.append(("set", bits_ok(e, 0), e.arg(1), e.arg(2)))
    return 0


def on_clear(e):
    CALLS.append(("clear", bits_ok(e, 0), e.arg(1), e.arg(2)))
    return 0


def on_test(e):
    CALLS.append(("test", bits_ok(e, 0), e.arg(1), e.arg(2)))
    return STATE["bit15"]


def on_get(e):
    CALLS.append(("get", e.mu.reg_read(UC_X86_REG_ECX) == STATE["game"], e.mu.reg_read(UC_X86_REG_EDX)))
    return STATE["record"]


def on_notify(e):
    CALLS.append(("notify", e.mu.reg_read(UC_X86_REG_ECX) == STATE["game"],
                  e.mu.reg_read(UC_X86_REG_EDX), e.arg(0), e.arg(1),
                  e.read(STATE["record"] + 0xA, 1)[0]))
    return 0


def setup(machine):
    machine.hook(QUEST_BITS, on_bits, 1)
    machine.hook(SET_BIT, on_set, 3)
    machine.hook(CLEAR_BIT, on_clear, 3)
    machine.hook(TEST_BIT, on_test, 3)
    machine.hook(GET_RECORD, on_get, 0)
    machine.hook(NOTIFY, on_notify, 2)


def run_case(machine, case):
    CALLS.clear()
    game = machine.alloc(0x80)
    player = machine.alloc(0x20)
    table = machine.alloc(0x40)
    bits = [machine.alloc(0x10) for _ in range(3)]
    record = machine.alloc(0x20)
    machine.mu.mem_write(game + 0x6D, bytes([case["diff"]]))
    for i, b in enumerate(bits):
        machine.w32(table + 0x10 + 4 * i, b)
    machine.mu.mem_write(record + 0xA, b"\xee")
    STATE.update(game=game, player=player, table=table, bits=bits[case["diff"]], record=record,
                 bit15=case["bit15"])
    machine.call(FUNC, ecx=game, edx=player, limit=LIMIT, require_return=True)
    return machine.read(record + 0xA, 1)[0], list(CALLS)


def model(case, quest=0x29, done_bit=0xF, record_id=0x1E):
    calls = [("bits", True), ("set", True, quest, 0), ("clear", True, quest, 1),
             ("test", True, quest, done_bit)]
    if case["bit15"]:
        return 0xEE, calls
    calls.append(("get", True, record_id))
    calls.append(("notify", True, 0x6E1B38, 0x6E1B54, 0xE5, 0))
    return 0, calls


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "quest_0x28":
        return model(case, quest=0x28)
    if name == "done_bit_0xe":
        return model(case, done_bit=0xE)
    if name == "record_0x1d":
        return model(case, record_id=0x1D)
    if name == "bit15_inverted":
        return model(dict(case, bit15=0 if case["bit15"] else 1))
    raise ValueError(name)


MUTATIONS = {
    "quest_0x28": "quest 0x28 changed instead of 0x29",
    "done_bit_0xe": "bit 0xe tested instead of 0xf",
    "record_0x1d": "record 0x1d looked up instead of 0x1e",
    "bit15_inverted": "record cleared when bit 0xf is set",
}

FIXED_CASES = [
    {"diff": 0, "bit15": 0},
    {"diff": 1, "bit15": 0},
    {"diff": 2, "bit15": 0},
    {"diff": 0, "bit15": 1},
    {"diff": 2, "bit15": 1},
    {"diff": 1, "bit15": 5},
]


def make_case(rng):
    return {"diff": rng.randrange(3), "bit15": rng.choice([0, 0, 1])}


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
