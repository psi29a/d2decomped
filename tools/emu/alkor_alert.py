# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_005b72b0 (alkor_alert) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python alkor_alert.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_005b72b0

FUN_005b72b0 (0x005b72b0..0x005b7307, 88 bytes) is Alkor's "!": ECX the quest
record, EDX the npc class, three stack arguments (ret 0xc), the second the
player and the third the player's quest flags. It returns 0 unless the npc is
0xfe. When the record's +0xc byte is 1 and both FUN_0065c310(flags, 0x11, 0)
and FUN_0065c310(flags, 0x11, 0xf) are 0 it returns 1. Otherwise it returns 1
when FUN_00558110(ECX record +4, EDX player, 0x20626262) is nonzero, else 0.
The result is in AL. The callees are stubbed and recorded.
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

FUNC = 0x005B72B0
GET_BIT = 0x0065C310
HAS_ITEM = 0x00558110

STATE = {}
CALLS = []


def on_get_bit(e):
    CALLS.append(("bit", e.arg(0), e.arg(1), e.arg(2)))
    return STATE["bits"].get(e.arg(2), 0)


def on_has_item(e):
    CALLS.append(("item", e.mu.reg_read(UC_X86_REG_ECX), e.mu.reg_read(UC_X86_REG_EDX), e.arg(0)))
    return STATE["item"]


def setup(machine):
    machine.hook(GET_BIT, on_get_bit, 3)
    machine.hook(HAS_ITEM, on_has_item, 1)


def run_case(machine, case):
    CALLS.clear()
    rec = machine.alloc(0x20)
    machine.mu.mem_write(rec + 0x0C, bytes([case["state"]]))
    machine.w32(rec + 4, case["game"])
    STATE["bits"] = {0: case["bit0"], 0xF: case["bit15"]}
    STATE["item"] = case["item"]
    eax = machine.call(FUNC, case["player"], case["flags"], 0, ecx=rec, edx=case["npc"],
                       limit=LIMIT, require_return=True)
    return eax & 0xFF, list(CALLS)


def model(case, npc=0xFE, word=0x11, code=0x20626262):
    calls = []
    if case["npc"] != npc:
        return 0, calls
    if case["state"] == 1:
        calls.append(("bit", case["flags"], word, 0))
        if case["bit0"] == 0:
            calls.append(("bit", case["flags"], word, 0xF))
            if case["bit15"] == 0:
                return 1, calls
    calls.append(("item", case["game"], case["player"], code))
    return (1 if case["item"] != 0 else 0), calls


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "npc_ff":
        return model(case, npc=0xFF)
    if name == "word_12":
        return model(case, word=0x12)
    if name == "code_changed":
        return model(case, code=0x20626263)
    if name == "state_ignored":
        return model(dict(case, state=1))
    raise ValueError(name)


MUTATIONS = {
    "npc_ff": "npc 0xff accepted instead of 0xfe",
    "word_12": "quest word 0x12 read",
    "code_changed": "item code 0x20626263 looked for",
    "state_ignored": "the quest bits read whatever the +0xc state",
}

FIXED_CASES = [
    {"npc": 0xFE, "state": 1, "bit0": 0, "bit15": 0, "item": 0, "game": 1, "player": 2, "flags": 3},
    {"npc": 0xFE, "state": 1, "bit0": 1, "bit15": 0, "item": 0, "game": 1, "player": 2, "flags": 3},
    {"npc": 0xFE, "state": 1, "bit0": 0, "bit15": 1, "item": 1, "game": 4, "player": 5, "flags": 6},
    {"npc": 0xFE, "state": 2, "bit0": 0, "bit15": 0, "item": 0, "game": 4, "player": 5, "flags": 6},
    {"npc": 0xFF, "state": 1, "bit0": 0, "bit15": 0, "item": 1, "game": 4, "player": 5, "flags": 6},
    {"npc": 0xFE, "state": 0, "bit0": 0, "bit15": 0, "item": 5, "game": 7, "player": 8, "flags": 9},
    {"npc": 0xFFFFFE, "state": 1, "bit0": 0, "bit15": 0, "item": 0, "game": 7, "player": 8, "flags": 9},
]


def make_case(rng):
    return {"npc": rng.choice([0xFE, 0xFE, 0xFE, 0xFF, 0xFD, 0x1FE]),
            "state": rng.choice([0, 1, 1, 2]), "bit0": rng.choice([0, 0, 1]),
            "bit15": rng.choice([0, 0, 1]), "item": rng.choice([0, 0, 1, 9]),
            "game": rng.randrange(1 << 32), "player": rng.randrange(1 << 32),
            "flags": rng.randrange(1 << 32)}


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", default=os.environ.get("D2_GAME_EXE", ""))
    ap.add_argument("--count", type=int, default=30)
    ap.add_argument("--seed", type=int, default=605)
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
    print(f"PASS: alkor_alert ({len(cases)} cases, {len(MUTATIONS)} mutants)")


if __name__ == "__main__":
    main()
