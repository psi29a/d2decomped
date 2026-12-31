# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0058dd30 (baal_kill_credit) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python baal_kill_credit.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_0058dd30

FUN_0058dd30 (0x0058dd30..0x0058dd87, 88 bytes) credits a player for Baal's
death: ESI the player's quest flags, EDI the game, one stack argument (ret 4)
the player. It sets bits 0xd and 0 of quest 0x28 with FUN_0065c360(flags,
0x28, bit), calls FUN_00538680(FUN_005531c0(player, 0x1a2, game +0x6d), EDX 5,
game +0x6d), then looks up quest record 0x24 with FUN_00543640(game, 0x24);
when it exists the dword at its data (+0x18) +0x88 is incremented. The
callees are stubbed and recorded.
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

FUNC = 0x0058DD30
SET_BIT = 0x0065C360
PLAYER_QUEST = 0x005531C0
SET_STATE = 0x00538680
GET_QUEST = 0x00543640

STATE = {}
CALLS = []


def on_set_bit(e):
    CALLS.append(("set_bit", e.arg(0), e.arg(1), e.arg(2)))
    return 0


def on_player_quest(e):
    # ret 4: only the first stack argument is popped, the difficulty stays
    # on the stack as FUN_00538680's argument.
    CALLS.append(("player_quest", e.mu.reg_read(UC_X86_REG_ECX), e.mu.reg_read(UC_X86_REG_EDX),
                  e.arg(0), e.arg(1)))
    return STATE["pq"]


def on_set_state(e):
    CALLS.append(("state", e.mu.reg_read(UC_X86_REG_ECX), e.mu.reg_read(UC_X86_REG_EDX), e.arg(0)))
    return 0


def on_get_quest(e):
    CALLS.append(("quest", e.mu.reg_read(UC_X86_REG_ECX), e.mu.reg_read(UC_X86_REG_EDX)))
    return STATE["rec"]


def setup(machine):
    machine.hook(SET_BIT, on_set_bit, 3)
    machine.hook(PLAYER_QUEST, on_player_quest, 1)
    machine.hook(SET_STATE, on_set_state, 1)
    machine.hook(GET_QUEST, on_get_quest, 0)


def run_case(machine, case):
    CALLS.clear()
    game = machine.alloc(0x80)
    flags = machine.alloc(0x10)
    player = machine.alloc(0x10)
    rec = machine.alloc(0x20)
    data = machine.alloc(0xA0)
    pq = machine.alloc(0x10)
    machine.mu.mem_write(game + 0x6D, bytes([case["diff"]]))
    machine.w32(rec + 0x18, data)
    machine.w32(data + 0x88, case["count"])
    STATE["pq"] = pq
    STATE["rec"] = 0 if case["null"] else rec
    machine.call(FUNC, player, limit=LIMIT, require_return=True, regs={"esi": flags, "edi": game})
    run = (game, flags, player, pq, machine.r32(data + 0x88), list(CALLS))
    case["_run"] = run
    return run[4], run[5]


def model(case, run, quest=0x28, record=0x24, state=5):
    game, flags, player, pq, _, _ = run
    calls = [("set_bit", flags, quest, 0xD),
             ("set_bit", flags, quest, 0),
             ("player_quest", player, 0x6E1AF0, 0x1A2, case["diff"]),
             ("state", pq, state, case["diff"]),
             ("quest", game, record)]
    count = case["count"] if case["null"] else (case["count"] + 1) & 0xFFFFFFFF
    return count, calls


def predict(case):
    return model(case, case["_run"])


def mutated_predict(name, case):
    run = case["_run"]
    if name == "quest_29":
        return model(case, run, quest=0x29)
    if name == "record_25":
        return model(case, run, record=0x25)
    if name == "state_4":
        return model(case, run, state=4)
    if name == "count_kept":
        _, calls = model(case, run)
        return case["count"], calls
    raise ValueError(name)


MUTATIONS = {
    "quest_29": "bits set on quest 0x29",
    "record_25": "quest record 0x25 looked up",
    "state_4": "FUN_00538680 called with 4",
    "count_kept": "data +0x88 not incremented",
}

FIXED_CASES = [
    {"diff": 0, "count": 0, "null": False},
    {"diff": 1, "count": 5, "null": True},
    {"diff": 2, "count": 0xFFFFFFFF, "null": False},
    {"diff": 0xFF, "count": 7, "null": False},
]


def make_case(rng):
    return {"diff": rng.choice([0, 1, 2, 0xFF]), "null": rng.randrange(3) == 0,
            "count": rng.choice([0, 1, 0xFFFFFFFF, rng.randrange(1 << 32)])}


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", default=os.environ.get("D2_GAME_EXE", ""))
    ap.add_argument("--count", type=int, default=30)
    ap.add_argument("--seed", type=int, default=604)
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
    print(f"PASS: baal_kill_credit ({len(cases)} cases, {len(MUTATIONS)} mutants)")


if __name__ == "__main__":
    main()
