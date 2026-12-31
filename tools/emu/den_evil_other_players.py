# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00590080 (den_evil_other_players) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python den_evil_other_players.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_00590080

FUN_00590080 (0x00590080..0x005900db, 92 bytes) credits a player who did not
take part in clearing the Den of Evil: ECX the game, EDX the player, one
stack argument (ret 4). It reads the player's quest flags (player data from
FUN_006221a0 of the player, +0x10 + 4 * difficulty, the game's +0x6d byte).
When neither bit 0 nor bit 1 of quest 1 is 1 (FUN_0065c310), it sets bit 0xe
with FUN_0065c360(flags, 1, 0xe), calls FUN_00545920(player, EDX 1, 0) and
FUN_005455b0(game, player). It returns 0. The callees are stubbed and
recorded.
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

FUNC = 0x00590080
PLAYER_DATA = 0x006221A0
GET_BIT = 0x0065C310
SET_BIT = 0x0065C360
SEND = 0x00545920
NOTIFY = 0x005455B0

STATE = {}
CALLS = []


def on_player_data(e):
    CALLS.append(("player_data", e.arg(0)))
    return STATE["pdata"]


def on_get_bit(e):
    CALLS.append(("bit", e.arg(0), e.arg(1), e.arg(2)))
    return STATE["bits"].get(e.arg(2), 0)


def on_set_bit(e):
    CALLS.append(("set_bit", e.arg(0), e.arg(1), e.arg(2)))
    return 0


def on_send(e):
    CALLS.append(("send", e.mu.reg_read(UC_X86_REG_ECX), e.mu.reg_read(UC_X86_REG_EDX), e.arg(0)))
    return 0


def on_notify(e):
    CALLS.append(("notify", e.mu.reg_read(UC_X86_REG_ECX), e.mu.reg_read(UC_X86_REG_EDX)))
    return 0


def setup(machine):
    machine.hook(PLAYER_DATA, on_player_data, 1)
    machine.hook(GET_BIT, on_get_bit, 3)
    machine.hook(SET_BIT, on_set_bit, 3)
    machine.hook(SEND, on_send, 1)
    machine.hook(NOTIFY, on_notify, 0)


def run_case(machine, case):
    CALLS.clear()
    game = machine.alloc(0x80)
    player = machine.alloc(0x10)
    pdata = machine.alloc(0x40)
    flags = [machine.alloc(0x10) for _ in range(4)]
    machine.mu.mem_write(game + 0x6D, bytes([case["diff"]]))
    for d in range(4):
        machine.w32(pdata + 0x10 + 4 * d, flags[d])
    STATE["pdata"] = pdata
    STATE["bits"] = {0: case["bit0"], 1: case["bit1"]}
    eax = machine.call(FUNC, 0, ecx=game, edx=player, limit=LIMIT, require_return=True)
    run = (game, player, flags, eax, list(CALLS))
    case["_run"] = run
    return run[3], run[4]


def model(case, run, word=1, mark=0xE, exact=True):
    game, player, flags, _, _ = run

    def hit(v):
        return v == 1 if exact else v != 0

    calls = [("player_data", player)]
    f = flags[case["diff"]]
    calls.append(("bit", f, word, 0))
    if not hit(case["bit0"]):
        calls.append(("bit", f, word, 1))
        if not hit(case["bit1"]):
            calls.append(("set_bit", f, word, mark))
            calls.append(("send", player, 1, 0))
            calls.append(("notify", game, player))
    return 0, calls


def predict(case):
    return model(case, case["_run"])


def mutated_predict(name, case):
    run = case["_run"]
    if name == "word_2":
        return model(case, run, word=2)
    if name == "mark_d":
        return model(case, run, mark=0xD)
    if name == "nonzero_is_set":
        return model(case, run, exact=False)
    if name == "returns_1":
        _, calls = model(case, run)
        return 1, calls
    raise ValueError(name)


MUTATIONS = {
    "word_2": "quest word 2 read",
    "mark_d": "bit 0xd set instead of 0xe",
    "nonzero_is_set": "a bit result other than 1 treated as set",
    "returns_1": "returns 1",
}

FIXED_CASES = [
    {"diff": 0, "bit0": 0, "bit1": 0},
    {"diff": 1, "bit0": 1, "bit1": 0},
    {"diff": 2, "bit0": 0, "bit1": 1},
    {"diff": 3, "bit0": 2, "bit1": 2},
    {"diff": 0, "bit0": 2, "bit1": 1},
    {"diff": 2, "bit0": 1, "bit1": 1},
]


def make_case(rng):
    return {"diff": rng.randrange(4), "bit0": rng.choice([0, 0, 1, 2]),
            "bit1": rng.choice([0, 0, 1, 2])}


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", default=os.environ.get("D2_GAME_EXE", ""))
    ap.add_argument("--count", type=int, default=30)
    ap.add_argument("--seed", type=int, default=613)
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
        case["_actual"] = actual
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
    print(f"PASS: den_evil_other_players ({len(cases)} cases, {len(MUTATIONS)} mutants)")


if __name__ == "__main__":
    main()
