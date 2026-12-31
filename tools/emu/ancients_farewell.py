# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0058d5e0 (ancients_farewell) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python ancients_farewell.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_0058d5e0

FUN_0058d5e0 (0x0058d5e0..0x0058d63a, 91 bytes) is the Ancients' farewell
object operated, ECX the event (+0 the game, +4 the object, +8 the player).
It reads the player's quest flags (player data from FUN_006221a0 of the
player, +0x10 + 4 * difficulty, the game's +0x6d byte) and returns 0 unless
bit 0 of quest 0x27 is set (FUN_0065c310). When it is set, it reads the
flags again the same way and, when bit 4 of quest 0x27 is clear, calls
FUN_005456a0(ECX player, EDX object, 0x4ec9). It always returns 0.
The callees are stubbed and recorded.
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

FUNC = 0x0058D5E0
PLAYER_DATA = 0x006221A0
GET_BIT = 0x0065C310
SAY = 0x005456A0

STATE = {}
CALLS = []


def on_player_data(e):
    CALLS.append(("player_data", e.arg(0)))
    return STATE["pdata"]


def on_get_bit(e):
    CALLS.append(("bit", e.arg(0), e.arg(1), e.arg(2)))
    return STATE["bits"].get(e.arg(2), 0)


def on_say(e):
    CALLS.append(("say", e.mu.reg_read(UC_X86_REG_ECX), e.mu.reg_read(UC_X86_REG_EDX), e.arg(0)))
    return 0


def setup(machine):
    machine.hook(PLAYER_DATA, on_player_data, 1)
    machine.hook(GET_BIT, on_get_bit, 3)
    machine.hook(SAY, on_say, 1)


def run_case(machine, case):
    CALLS.clear()
    event = machine.alloc(0x10)
    game = machine.alloc(0x80)
    obj = machine.alloc(0x10)
    player = machine.alloc(0x10)
    pdata = machine.alloc(0x40)
    flags = [machine.alloc(0x10) for _ in range(4)]
    machine.w32(event, game)
    machine.w32(event + 4, obj)
    machine.w32(event + 8, player)
    machine.mu.mem_write(game + 0x6D, bytes([case["diff"]]))
    for d in range(4):
        machine.w32(pdata + 0x10 + 4 * d, flags[d])
    STATE["pdata"] = pdata
    STATE["bits"] = {0: case["bit0"], 4: case["bit4"]}
    eax = machine.call(FUNC, ecx=event, limit=LIMIT, require_return=True)
    run = (player, obj, flags, eax, list(CALLS))
    case["_run"] = run
    return eax, list(CALLS)


def model(case, run, word=0x27, speech=0x4EC9, done_bit=4):
    player, obj, flags, _, _ = run
    calls = [("player_data", player)]
    f = flags[case["diff"]]
    calls.append(("bit", f, word, 0))
    if case["bit0"] != 0:
        calls.append(("player_data", player))
        calls.append(("bit", f, word, done_bit))
        if case["bit4"] == 0:
            calls.append(("say", player, obj, speech))
    return 0, calls


def predict(case):
    return model(case, case["_run"])


def mutated_predict(name, case):
    run = case["_run"]
    if name == "word_28":
        return model(case, run, word=0x28)
    if name == "speech_other":
        return model(case, run, speech=0x4ECA)
    if name == "bit_5":
        return model(case, run, done_bit=5)
    if name == "bit0_inverted":
        return model(dict(case, bit0=0 if case["bit0"] else 1), run)
    raise ValueError(name)


MUTATIONS = {
    "word_28": "quest word 0x28 read",
    "speech_other": "speech 0x4eca played",
    "bit_5": "bit 5 tested instead of bit 4",
    "bit0_inverted": "the farewell said when bit 0 is clear",
}

FIXED_CASES = [
    {"diff": 0, "bit0": 1, "bit4": 0},
    {"diff": 1, "bit0": 1, "bit4": 1},
    {"diff": 2, "bit0": 0, "bit4": 0},
    {"diff": 3, "bit0": 2, "bit4": 0},
    {"diff": 1, "bit0": 0, "bit4": 1},
]


def make_case(rng):
    return {"diff": rng.randrange(4), "bit0": rng.choice([0, 1, 1, 2]), "bit4": rng.choice([0, 0, 1])}


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", default=os.environ.get("D2_GAME_EXE", ""))
    ap.add_argument("--count", type=int, default=30)
    ap.add_argument("--seed", type=int, default=610)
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
    print(f"PASS: ancients_farewell ({len(cases)} cases, {len(MUTATIONS)} mutants)")


if __name__ == "__main__":
    main()
