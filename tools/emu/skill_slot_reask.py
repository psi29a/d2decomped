# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00461180 (skill_slot_reask) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python skill_slot_reask.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_00461180

FUN_00461180 (0x00461180..0x004611e1, 98 bytes) re-asks a skill slot: EAX
the unit, ESI the slot {id, guid}, one stack argument (ret 4). It finds the
skill node with FUN_006439b0(unit, guid) (EDX the slot id) and returns 1
when there is none. Otherwise FUN_004610c0(arg) with EBX the address of the
node pointer decides; 0 returns 0. Otherwise the slot id becomes
FUN_00643ce0(node, 0x6d6a34, 0x32c), and the slot guid becomes -1 when the
id changed. It returns 1. The callees are stubbed and recorded.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_EBX, UC_X86_REG_ECX, UC_X86_REG_EDX

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
LIMIT = 4000

FUNC = 0x00461180
FIND_NODE = 0x006439B0
CHECK = 0x004610C0
NODE_ID = 0x00643CE0

STATE = {}
CALLS = []


def on_find(e):
    CALLS.append(("find", e.mu.reg_read(UC_X86_REG_ECX), e.mu.reg_read(UC_X86_REG_EDX), e.arg(0)))
    return 0 if STATE["nnull"] else STATE["node"]


def on_check(e):
    slot = e.mu.reg_read(UC_X86_REG_EBX)
    CALLS.append(("check", e.r32(slot), e.arg(0)))
    if STATE["replace"]:
        e.w32(slot, STATE["replacement"])
    return STATE["check"]


def on_id(e):
    CALLS.append(("id", e.arg(0), e.arg(1), e.arg(2)))
    return STATE["newid"]


def setup(machine):
    machine.hook(FIND_NODE, on_find, 1)
    machine.hook(CHECK, on_check, 1)
    machine.hook(NODE_ID, on_id, 3)


def run_case(machine, case):
    CALLS.clear()
    unit = machine.alloc(0x10)
    slot = machine.alloc(0x10)
    node = machine.alloc(0x10)
    replacement = machine.alloc(0x10)
    STATE["replacement"] = replacement
    STATE["replace"] = case.get("replace", False)
    machine.w32(slot, case["sid"])
    machine.w32(slot + 4, case["guid"])
    STATE["node"] = node
    STATE["nnull"] = case["nnull"]
    STATE["check"] = case["check"]
    STATE["newid"] = case["newid"]
    eax = machine.call(FUNC, case["arg"], limit=LIMIT, require_return=True,
                       regs={"eax": unit, "esi": slot})
    case["_p"] = (unit, node, replacement)
    return eax, machine.r32(slot), machine.r32(slot + 4), list(CALLS)


def model(case, line=0x32C, keep_original=False):
    unit, node, replacement = case["_p"]
    calls = [("find", unit, case["sid"], case["guid"])]
    sid, guid = case["sid"], case["guid"]
    if case["nnull"]:
        return 1, sid, guid, calls
    calls.append(("check", node, case["arg"]))
    if case["check"] == 0:
        return 0, sid, guid, calls
    current = replacement if case.get("replace", False) and not keep_original else node
    calls.append(("id", current, 0x6D6A34, line))
    if case["newid"] != sid:
        guid = 0xFFFFFFFF
    sid = case["newid"]
    return 1, sid, guid, calls


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "line_32b":
        return model(case, line=0x32B)
    if name == "null_returns_0":
        r = model(case)
        if case["nnull"]:
            return (0,) + r[1:]
        return r
    if name == "guid_kept":
        r = model(case)
        return r[0], r[1], case["guid"] if not (not case["nnull"] and case["check"] == 0) else r[2], r[3]
    if name == "check_inverted":
        c = dict(case, check=0 if case["check"] != 0 else 1)
        return model(c)
    if name == "original_node":
        return model(case, keep_original=True)
    raise ValueError(name)


MUTATIONS = {
    "line_32b": "FUN_00643ce0 called with line 0x32b",
    "null_returns_0": "no node returns 0",
    "guid_kept": "guid kept when the id changed",
    "check_inverted": "FUN_004610c0 result inverted",
    "original_node": "original node used after FUN_004610c0 replaces it",
}

FIXED_CASES = [
    {"nnull": False, "check": 1, "sid": 5, "guid": 77, "newid": 6, "arg": 9, "replace": True},
    {"nnull": False, "check": 1, "sid": 5, "guid": 77, "newid": 6, "arg": 9},
    {"nnull": False, "check": 1, "sid": 5, "guid": 77, "newid": 5, "arg": 9},
    {"nnull": False, "check": 0, "sid": 5, "guid": 77, "newid": 6, "arg": 9},
    {"nnull": True, "check": 1, "sid": 5, "guid": 77, "newid": 6, "arg": 9},
]


def make_case(rng):
    return {"nnull": rng.randrange(5) == 0, "check": rng.choice([0, 1, 2]), "sid": rng.randrange(1 << 32),
            "guid": rng.randrange(1 << 32), "newid": rng.choice([rng.randrange(1 << 32)]), "arg": rng.randrange(1 << 32)}


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", default=os.environ.get("D2_GAME_EXE", ""))
    ap.add_argument("--count", type=int, default=30)
    ap.add_argument("--seed", type=int, default=627)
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
    print(f"PASS: skill_slot_reask ({len(cases)} cases, {len(MUTATIONS)} mutants)")


if __name__ == "__main__":
    main()
