# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00591080 (burial_alert) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python burial_alert.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_00591080

FUN_00591080 (0x00591080..0x005910e2, 99 bytes) is the balloon over
Kashya for the Burial Grounds quest: ECX the quest, EDX the NPC class, three
stack arguments (ret 0xc), the second of them the player's quest bits. It
returns 0 unless the NPC class is 0x96 and quest bit 0
(FUN_0065c310(bits, quest +0xe0, 0)) is not 1. Then, when the quest state
byte +0xc is 1 and bit 1 is 0, it returns 1; otherwise it returns 1 when bit
1 is 1, else 0. FUN_0065c310 is stubbed from the case's bits.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
LIMIT = 4000

FUNC = 0x00591080
QUEST_BIT = 0x0065C310

STATE = {}
CALLS = []


def on_bit(e):
    bit = e.arg(2)
    CALLS.append(("bit", e.arg(0), e.arg(1), bit))
    return (STATE["bits"] >> bit) & 1 if bit < 2 else 0


def setup(machine):
    machine.hook(QUEST_BIT, on_bit, 3)


def run_case(machine, case):
    CALLS.clear()
    quest = machine.alloc(0x100)
    bits = machine.alloc(0x10)
    machine.w32(quest + 0xE0, case["qid"])
    machine.mu.mem_write(quest + 0xC, bytes([case["state"]]))
    STATE["bits"] = case["bits"]
    eax = machine.call(FUNC, case["a0"], bits, case["a2"], ecx=quest, edx=case["npc"],
                       limit=LIMIT, require_return=True)
    case["_bits"] = bits
    return eax & 0xFF, list(CALLS)


def model(case, npc=0x96):
    bits = case["_bits"]
    calls = []
    if case["npc"] != npc:
        return 0, calls
    calls.append(("bit", bits, case["qid"], 0))
    if case["bits"] & 1:
        return 0, calls
    if case["state"] == 1:
        calls.append(("bit", bits, case["qid"], 1))
        if not (case["bits"] & 2):
            return 1, calls
    calls.append(("bit", bits, case["qid"], 1))
    return (1 if case["bits"] & 2 else 0), calls


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "npc_97":
        return model(case, npc=0x97)
    if name == "state_2":
        c = dict(case, state=1 if case["state"] == 2 else case["state"])
        return model(c)
    if name == "bit0_ignored":
        r = model(case)
        if case["npc"] == 0x96 and case["bits"] & 1:
            c = dict(case, bits=case["bits"] & ~1)
            rr = model(c)
            return rr[0], r[1] + rr[1][1:]
        return r
    if name == "bit1_inverted":
        r = model(case)
        if case["npc"] == 0x96 and not (case["bits"] & 1) and not (case["state"] == 1 and not (case["bits"] & 2)):
            return 1 - r[0], r[1]
        return r
    raise ValueError(name)


MUTATIONS = {
    "npc_97": "NPC class 0x97 accepted",
    "state_2": "state 2 treated as state 1",
    "bit0_ignored": "quest bit 0 ignored",
    "bit1_inverted": "quest bit 1 inverted",
}

FIXED_CASES = [
    {"npc": 0x96, "state": 1, "bits": 0, "qid": 3, "a0": 0, "a2": 0},
    {"npc": 0x96, "state": 2, "bits": 0, "qid": 3, "a0": 0, "a2": 0},
    {"npc": 0x96, "state": 2, "bits": 2, "qid": 3, "a0": 0, "a2": 0},
    {"npc": 0x96, "state": 1, "bits": 1, "qid": 3, "a0": 0, "a2": 0},
    {"npc": 0x97, "state": 1, "bits": 0, "qid": 3, "a0": 0, "a2": 0},
    {"npc": 0x96, "state": 1, "bits": 2, "qid": 3, "a0": 0, "a2": 0},
]


def make_case(rng):
    return {"npc": rng.choice([0x96, 0x96, 0x96, 0x97, 0x95]), "state": rng.choice([0, 1, 1, 2, 3]),
            "bits": rng.randrange(4), "qid": rng.randrange(1 << 32), "a0": rng.randrange(1 << 32),
            "a2": rng.randrange(1 << 32)}


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", default=os.environ.get("D2_GAME_EXE", ""))
    ap.add_argument("--count", type=int, default=30)
    ap.add_argument("--seed", type=int, default=631)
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
    print(f"PASS: burial_alert ({len(cases)} cases, {len(MUTATIONS)} mutants)")


if __name__ == "__main__":
    main()
