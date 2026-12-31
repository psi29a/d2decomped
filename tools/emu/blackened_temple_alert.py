# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_005bad60 (blackened_temple_alert) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python blackened_temple_alert.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_005bad60

FUN_005bad60 (0x005bad60..0x005badba, 91 bytes) is the Blackened Temple's
"!": ECX the quest record, EDX the npc class, three stack arguments (ret 0xc),
the third the player's quest flags. It returns 0 when bit 0 of quest 0x15 is
set (FUN_0065c310(flags, 0x15, 0)). For npc 0xff it returns 1 when the
record's +0xc byte is 1, else 0. For npc 0xf5 it returns 1 when bit 4 of
quest 0x15 is set and the byte at the record's data (+0x18) +0xc is 0, else
0. Any other npc returns 0. The result is in AL. FUN_0065c310 is stubbed and
recorded.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
LIMIT = 4000

FUNC = 0x005BAD60
GET_BIT = 0x0065C310

STATE = {}
CALLS = []


def on_get_bit(e):
    CALLS.append(("bit", e.arg(0), e.arg(1), e.arg(2)))
    return STATE["bits"].get(e.arg(2), 0)


def setup(machine):
    machine.hook(GET_BIT, on_get_bit, 3)


def run_case(machine, case):
    CALLS.clear()
    rec = machine.alloc(0x20)
    data = machine.alloc(0x10)
    machine.mu.mem_write(rec + 0x0C, bytes([case["state"]]))
    machine.w32(rec + 0x18, data)
    machine.mu.mem_write(data + 0x0C, bytes([case["broken"]]))
    STATE["bits"] = {0: case["bit0"], 4: case["bit4"]}
    eax = machine.call(FUNC, 0, case["flags"], 0, ecx=rec, edx=case["npc"],
                       limit=LIMIT, require_return=True)
    return eax & 0xFF, list(CALLS)


def model(case, ormus=0xFF, cain=0xF5, word=0x15, cain_bit=4):
    calls = [("bit", case["flags"], word, 0)]
    if case["bit0"] != 0:
        return 0, calls
    if case["npc"] == ormus:
        return (1 if case["state"] == 1 else 0), calls
    if case["npc"] != cain:
        return 0, calls
    calls.append(("bit", case["flags"], word, cain_bit))
    if case["bit4"] == 0 or case["broken"] != 0:
        return 0, calls
    return 1, calls


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "ormus_fe":
        return model(case, ormus=0xFE)
    if name == "cain_f4":
        return model(case, cain=0xF4)
    if name == "cain_bit_3":
        return model(case, cain_bit=3)
    if name == "broken_ignored":
        return model(dict(case, broken=0))
    if name == "word_14":
        return model(case, word=0x14)
    raise ValueError(name)


MUTATIONS = {
    "ormus_fe": "npc 0xfe treated as Ormus",
    "cain_f4": "npc 0xf4 treated as Cain",
    "cain_bit_3": "bit 3 tested for Cain instead of bit 4",
    "broken_ignored": "the orb-broken byte ignored",
    "word_14": "quest word 0x14 read",
}

FIXED_CASES = [
    {"npc": 0xFF, "state": 1, "broken": 0, "bit0": 0, "bit4": 0, "flags": 0x10},
    {"npc": 0xFF, "state": 2, "broken": 0, "bit0": 0, "bit4": 0, "flags": 0x10},
    {"npc": 0xFF, "state": 1, "broken": 0, "bit0": 1, "bit4": 0, "flags": 0x10},
    {"npc": 0xF5, "state": 0, "broken": 0, "bit0": 0, "bit4": 1, "flags": 0x20},
    {"npc": 0xF5, "state": 0, "broken": 1, "bit0": 0, "bit4": 1, "flags": 0x20},
    {"npc": 0xF5, "state": 0, "broken": 0, "bit0": 0, "bit4": 0, "flags": 0x20},
    {"npc": 0xF5, "state": 0, "broken": 0, "bit0": 3, "bit4": 1, "flags": 0x20},
    {"npc": 0xF4, "state": 1, "broken": 0, "bit0": 0, "bit4": 1, "flags": 0x30},
    {"npc": 0xFE, "state": 1, "broken": 0, "bit0": 0, "bit4": 1, "flags": 0x30},
]


def make_case(rng):
    return {"npc": rng.choice([0xFF, 0xFF, 0xF5, 0xF5, 0xF4, 0xFE, 0x1FF]),
            "state": rng.choice([0, 1, 1, 2]), "broken": rng.choice([0, 0, 1]),
            "bit0": rng.choice([0, 0, 0, 1]), "bit4": rng.choice([0, 1, 1]),
            "flags": rng.randrange(1 << 32)}


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", default=os.environ.get("D2_GAME_EXE", ""))
    ap.add_argument("--count", type=int, default=30)
    ap.add_argument("--seed", type=int, default=611)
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
    print(f"PASS: blackened_temple_alert ({len(cases)} cases, {len(MUTATIONS)} mutants)")


if __name__ == "__main__":
    main()
