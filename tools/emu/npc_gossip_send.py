# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_005443b0 (npc_gossip_send) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python npc_gossip_send.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_005443b0

FUN_005443b0 (0x005443b0..0x0054440d, 94 bytes) sends an NPC gossip event,
ECX the game, EDX the player, stack arguments the NPC guid and a gossip id
word (ret 8). It builds a record: +0 the game, +4 0xb, +8 the NPC unit, +0xc
the player, +0x14 the NPC unit's id (+4), +0x18 the gossip id zero-extended.
The unit is null when the guid is -1; otherwise it is FUN_00552f60(guid)
with EDX 1 (ECX the game), and the id stays 0 when that is null. It then
calls FUN_005438e0(1, 1) with EDI the record and ECX the gossip id. The
record's +0x10 is never written. The callees are stubbed and recorded.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EDI

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
LIMIT = 4000

FUNC = 0x005443B0
FIND_UNIT = 0x00552F60
DISPATCH = 0x005438E0

STATE = {}
CALLS = []


def on_find(e):
    CALLS.append(("find", e.mu.reg_read(UC_X86_REG_ECX), e.mu.reg_read(UC_X86_REG_EDX), e.arg(0)))
    return 0 if STATE["unull"] else STATE["unit"]


def on_dispatch(e):
    rec = e.mu.reg_read(UC_X86_REG_EDI)
    fields = tuple(e.r32(rec + off) for off in (0, 4, 8, 0xC, 0x14, 0x18))
    CALLS.append(("dispatch", e.mu.reg_read(UC_X86_REG_ECX), e.arg(0), e.arg(1), fields))
    return 0


def setup(machine):
    machine.hook(FIND_UNIT, on_find, 1)
    machine.hook(DISPATCH, on_dispatch, 2)


def run_case(machine, case):
    CALLS.clear()
    unit = machine.alloc(0x10)
    machine.w32(unit + 4, case["uid"])
    STATE["unit"] = unit
    STATE["unull"] = case["unull"]
    machine.call(FUNC, case["guid"], case["gid"], ecx=case["game"], edx=case["player"],
                 limit=LIMIT, require_return=True)
    case["_unit"] = unit
    return list(CALLS)


def model(case, kind=0xB, mask=0xFFFF):
    unit = case["_unit"]
    calls = []
    u, uid = 0, 0
    if case["guid"] != 0xFFFFFFFF:
        calls.append(("find", case["game"], 1, case["guid"]))
        if not case["unull"]:
            u, uid = unit, case["uid"]
    rec = (case["game"], kind, u, case["player"], uid, case["gid"] & mask)
    calls.append(("dispatch", case["gid"] & 0xFFFF, 1, 1, rec))
    return calls


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "kind_a":
        return model(case, kind=0xA)
    if name == "id_byte":
        return model(case, mask=0xFF)
    if name == "minus_one_looked_up":
        calls = model(case)
        if case["guid"] == 0xFFFFFFFF:
            calls.insert(0, ("find", case["game"], 1, case["guid"]))
        return calls
    if name == "dispatch_ecx_game":
        calls = model(case)
        d = calls[-1]
        calls[-1] = (d[0], case["game"], d[2], d[3], d[4])
        return calls
    raise ValueError(name)


MUTATIONS = {
    "kind_a": "record +4 set to 0xa",
    "id_byte": "gossip id kept as a byte",
    "minus_one_looked_up": "guid -1 looked up too",
    "dispatch_ecx_game": "FUN_005438e0 called with ECX the game",
}

FIXED_CASES = [
    {"guid": 0xFFFFFFFF, "gid": 0x12345, "game": 0x1000, "player": 0x2000, "uid": 7, "unull": False},
    {"guid": 5, "gid": 0x1ABCD, "game": 0x1001, "player": 0x2001, "uid": 8, "unull": False},
    {"guid": 6, "gid": 3, "game": 0x1002, "player": 0x2002, "uid": 9, "unull": True},
    {"guid": 0xFFFFFFFE, "gid": 0xFFFF, "game": 0x1003, "player": 0x2003, "uid": 10, "unull": False},
]


def make_case(rng):
    return {"guid": rng.choice([0xFFFFFFFF, rng.randrange(1 << 32)]), "gid": rng.randrange(1 << 32),
            "game": rng.randrange(1, 1 << 32), "player": rng.randrange(1 << 32),
            "uid": rng.randrange(1 << 32), "unull": rng.randrange(4) == 0}


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", default=os.environ.get("D2_GAME_EXE", ""))
    ap.add_argument("--count", type=int, default=30)
    ap.add_argument("--seed", type=int, default=620)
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
    print(f"PASS: npc_gossip_send ({len(cases)} cases, {len(MUTATIONS)} mutants)")


if __name__ == "__main__":
    main()
