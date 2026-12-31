# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_005c1500 (affix_group_held) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python affix_group_held.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_005c1500

FUN_005c1500 (0x005c1500..0x005c1551, 82 bytes) takes the item in EDI and an
affix group in EBX and returns 1 when one of the item's six affix slots holds
an affix of that group, else 0. For slots 0..2 it reads the prefix id with
FUN_00627ec0(item, slot), then slots 0..2 the suffix id with
FUN_00627f80(item, slot); each id is zero-extended from 16 bits and looked up
with FUN_00633ee0. A side stops at its first id whose record is null. A record
whose +0x5c dword equals EBX ends the search with 1. The callees are stubbed
and recorded.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
LIMIT = 4000

FUNC = 0x005C1500
PREFIX_ID = 0x00627EC0
SUFFIX_ID = 0x00627F80
AFFIX_RECORD = 0x00633EE0

STATE = {}
CALLS = []
RECORDS = {}


def on_prefix(e):
    slot = e.arg(1)
    CALLS.append(("prefix", e.arg(0), slot))
    return STATE["prefix"][slot]


def on_suffix(e):
    slot = e.arg(1)
    CALLS.append(("suffix", e.arg(0), slot))
    return STATE["suffix"][slot]


def on_record(e):
    affix = e.arg(0)
    CALLS.append(("record", affix))
    group = STATE["records"].get(affix)
    if group is None:
        return 0
    return RECORDS[affix]


def setup(machine):
    machine.hook(PREFIX_ID, on_prefix, 2)
    machine.hook(SUFFIX_ID, on_suffix, 2)
    machine.hook(AFFIX_RECORD, on_record, 1)
    for affix in range(1, 13):
        RECORDS[affix] = machine.alloc(0x60)


def run_case(machine, case):
    CALLS.clear()
    item = machine.alloc(0x20)
    STATE["prefix"] = case["prefix"]
    STATE["suffix"] = case["suffix"]
    STATE["records"] = {a: g for a, g in case["records"].items()}
    for affix, group in case["records"].items():
        machine.w32(RECORDS[affix] + 0x5C, group)
    eax = machine.call(FUNC, limit=LIMIT, require_return=True,
                       regs={"edi": item, "ebx": case["group"]})
    case["_item"] = item
    return eax, list(CALLS)


def model(case, item, slots=3, mask=0xFFFF, stop_on_null=True):
    calls = []
    for side in ("prefix", "suffix"):
        for slot in range(slots):
            calls.append((side, item, slot))
            affix = case[side][slot] & mask
            calls.append(("record", affix))
            group = case["records"].get(affix)
            if group is None:
                if stop_on_null:
                    break
                continue
            if group == case["group"]:
                return 1, calls
    return 0, calls


def predict(case):
    return model(case, case["_item"])


def mutated_predict(name, case):
    item = case["_item"]
    if name == "two_slots":
        return model(case, item, slots=2)
    if name == "no_movzx":
        return model(case, item, mask=0xFFFFFFFF)
    if name == "null_continues":
        return model(case, item, stop_on_null=False)
    if name == "group_inverted":
        flipped = dict(case, group=case["group"] ^ 0xFFFFFFFF)
        return model(flipped, item)
    raise ValueError(name)


MUTATIONS = {
    "two_slots": "only slots 0 and 1 of each side scanned",
    "no_movzx": "affix ids not zero-extended from 16 bits",
    "null_continues": "a null record does not stop its side",
    "group_inverted": "the group comparison inverted",
}

NONE = {1: 5, 2: 6, 3: 7, 4: 8, 5: 9, 6: 10}

FIXED_CASES = [
    {"prefix": [1, 2, 3], "suffix": [4, 5, 6], "records": {**NONE, 1: 42}, "group": 42},
    {"prefix": [1, 2, 3], "suffix": [4, 5, 6], "records": {**NONE, 6: 42}, "group": 42},
    {"prefix": [1, 2, 3], "suffix": [4, 5, 6], "records": {**NONE, 3: 42}, "group": 42},
    {"prefix": [1, 2, 3], "suffix": [4, 5, 6], "records": dict(NONE), "group": 42},
    {"prefix": [0, 2, 3], "suffix": [4, 5, 6], "records": {**NONE, 3: 42}, "group": 42},
    {"prefix": [1, 0, 3], "suffix": [0, 5, 6], "records": {**NONE, 6: 42}, "group": 42},
    {"prefix": [0x10001, 2, 3], "suffix": [4, 5, 6], "records": {**NONE, 1: 42}, "group": 42},
    {"prefix": [1, 2, 3], "suffix": [4, 0x70005, 6], "records": {**NONE, 5: 42}, "group": 42},
    {"prefix": [1, 2, 3], "suffix": [4, 5, 6], "records": {**NONE, 4: 0xFFFFFFFF}, "group": 0xFFFFFFFF},
    {"prefix": [1, 2, 3], "suffix": [4, 5, 6], "records": {**NONE, 2: 0}, "group": 0},
]


def make_case(rng):
    records = {}
    for affix in range(1, 13):
        if rng.randrange(8):
            records[affix] = rng.choice([0, 1, 42, 42, 7, 0xFFFFFFFF])

    def ids():
        out = []
        for _ in range(3):
            v = 0 if rng.randrange(5) == 0 else rng.randrange(1, 13)
            if rng.randrange(4) == 0:
                v |= rng.randrange(1, 16) << 16
            out.append(v)
        return out

    return {"prefix": ids(), "suffix": ids(), "records": records,
            "group": rng.choice([0, 1, 42, 7, 0xFFFFFFFF])}


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", default=os.environ.get("D2_GAME_EXE", ""))
    ap.add_argument("--count", type=int, default=30)
    ap.add_argument("--seed", type=int, default=597)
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
    print(f"PASS: affix_group_held ({len(cases)} cases, {len(MUTATIONS)} mutants)")


if __name__ == "__main__":
    main()
