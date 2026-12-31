# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00596210 (andariel_killer_progress) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python andariel_killer_progress.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_00596210

FUN_00596210 (0x00596210..0x00596250, 65 bytes): ESI the player's quest
flags, two stack arguments (ret 8), the first a game and the second a
player. It calls FUN_0065c360(flags, 6, 0xd) then FUN_0065c360(flags, 6, 1),
then FUN_005531c0(player, 0x1c3) and FUN_00538680 with ECX that client,
EDX 1 and the game's difficulty byte (+0x6d) on the stack. The callees are
stubbed and recorded.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x00596210
SET_BIT = 0x0065C360
CLIENT = 0x005531C0
PROGRESS = 0x00538680
LIMIT = 2000

STATE = {}
CALLS = []


def on_set(e):
    CALLS.append(("set", e.arg(0), e.arg(1), e.arg(2)))
    return 0


def on_client(e):
    CALLS.append(("client", e.mu.reg_read(UC_X86_REG_ECX), e.arg(0)))
    return STATE["client"]


def on_progress(e):
    CALLS.append(("progress", e.mu.reg_read(UC_X86_REG_ECX), e.mu.reg_read(UC_X86_REG_EDX), e.arg(0)))
    return 0


def run_case(machine, case):
    CALLS.clear()
    STATE["client"] = case["client"]
    game = machine.alloc(0x80)
    machine.mu.mem_write(game + 0x6D, bytes([case["diff"]]))
    flags = machine.alloc(0x10)
    machine.call(FUNC, game, case["player"], regs={"esi": flags}, limit=LIMIT, require_return=True)
    return flags, list(CALLS)


def model(case, flags, first=0xD, second=1, edx=1, line=0x1C3):
    return [
        ("set", flags, 6, first),
        ("set", flags, 6, second),
        ("client", case["player"], line),
        ("progress", case["client"], edx, case["diff"]),
    ]


def predict(case):
    flags, _ = case["_run"]
    return model(case, flags)


def mutated_predict(name, case):
    flags, _ = case["_run"]
    if name == "bit_12":
        return model(case, flags, first=0xC)
    if name == "second_bit_2":
        return model(case, flags, second=2)
    if name == "edx_2":
        return model(case, flags, edx=2)
    if name == "line_1c2":
        return model(case, flags, line=0x1C2)
    if name == "bits_swapped":
        return model(case, flags, first=1, second=0xD)
    raise ValueError(name)


MUTATIONS = {
    "bit_12": "bit 12 set instead of bit 13",
    "second_bit_2": "bit 2 set instead of bit 1",
    "edx_2": "FUN_00538680 called with EDX 2",
    "line_1c2": "FUN_005531c0 called with line 0x1c2",
    "bits_swapped": "bit 1 set before bit 13",
}

FIXED_CASES = [
    {"player": 0x1000, "client": 0x2000, "diff": 0},
    {"player": 0x3000, "client": 0x4000, "diff": 2},
    {"player": 0, "client": 0, "diff": 1},
]


def make_case(rng):
    return {"player": rng.randrange(1 << 32), "client": rng.randrange(1 << 32), "diff": rng.randrange(256)}


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", default=os.environ.get("D2_GAME_EXE", ""))
    ap.add_argument("--count", type=int, default=30)
    ap.add_argument("--seed", type=int, default=567)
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
    machine.hook(SET_BIT, on_set, 3)
    machine.hook(CLIENT, on_client, 1)
    machine.hook(PROGRESS, on_progress, 1)
    results = []
    fails = []
    for idx, case in enumerate(cases):
        flags, calls = run_case(machine, case)
        case["_run"] = (flags, calls)
        results.append(calls)
        exp = predict(case)
        if actual_mismatch(calls, exp):
            fails.append(f"case {idx}: got {calls!r} != exp {exp!r}")

    if args.mutation_check and not fails:
        for mname, desc in MUTATIONS.items():
            if not any(mutated_predict(mname, c) != a for c, a in zip(cases, results, strict=True)):
                fails.append(f"mutant escaped: {mname} ({desc})")

    if fails:
        for line in fails:
            print("FAIL:", line)
        raise SystemExit(1)
    print(f"PASS: andariel_killer_progress ({len(cases)} cases, {len(MUTATIONS)} mutants)")


def actual_mismatch(a, b):
    return a != b


if __name__ == "__main__":
    main()
