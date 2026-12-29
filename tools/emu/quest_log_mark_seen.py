# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_004a2760 (quest_log_mark_seen) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python quest_log_mark_seen.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_004a2760

FUN_004a2760 (0x004a2760..0x004a27a7, 72 bytes) walks DAT_007bf2a0 entries
of stride 0x26a starting at 0x007bf3aa. For an entry whose dword at +0x265
is 0 it calls FUN_0065c360(FUN_004b32d0(), entry dword, 0xc) and
FUN_004785b0 with CL 0x58 and DX the entry word, then moves on. Entries
whose +0x265 dword is nonzero are skipped. A count <= 0 does nothing.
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
FUNC = 0x004A2760
COUNT = 0x007BF2A0
BASE = 0x007BF3AA
STRIDE = 0x26A
CLIENT = 0x007C0D43
GET_CLIENT = 0x004B32D0
SET_BIT = 0x0065C360
SEND = 0x004785B0
LIMIT = 5000

CALLS = []


def on_client(e):
    return e.r32(CLIENT)


def on_set(e):
    CALLS.append(("set", e.arg(0), e.arg(1), e.arg(2)))
    return 0


def on_send(e):
    CALLS.append(("send", e.mu.reg_read(UC_X86_REG_ECX) & 0xFF, e.mu.reg_read(UC_X86_REG_EDX) & 0xFFFF))
    return 0


def run_case(machine, case):
    CALLS.clear()
    machine.w32(COUNT, case["count"] & 0xFFFFFFFF)
    machine.w32(CLIENT, case["client"])
    for i, entry in enumerate(case["entries"]):
        addr = BASE + i * STRIDE
        machine.w32(addr, entry["id"])
        machine.w32(addr + 0x265, entry["seen"])
    machine.call(FUNC, limit=LIMIT, require_return=True)
    return list(CALLS)


def model(case, bit=0xC, op=0x58, stride=STRIDE, skip_nonzero=True):
    count = case["count"]
    if count & 0x80000000:
        count -= 1 << 32
    if count <= 0:
        return []
    calls = []
    for i in range(count):
        entry = case["entries"][i]
        if skip_nonzero and entry["seen"] != 0:
            continue
        calls.append(("set", case["client"], entry["id"], bit))
        calls.append(("send", op, entry["id"] & 0xFFFF))
    return calls


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "bit_11":
        return model(case, bit=0xB)
    if name == "op_57":
        return model(case, op=0x57)
    if name == "seen_ignored":
        return model(case, skip_nonzero=False)
    if name == "seen_inverted":
        flipped = dict(case, entries=[{"id": e["id"], "seen": 0 if e["seen"] else 1} for e in case["entries"]])
        return model(flipped)
    raise ValueError(name)


MUTATIONS = {
    "bit_11": "bit 11 set instead of bit 12",
    "op_57": "FUN_004785b0 called with CL 0x57",
    "seen_ignored": "entries already seen still marked",
    "seen_inverted": "only entries already seen marked",
}

FIXED_CASES = [
    {"count": 3, "client": 0x1111, "entries": [{"id": 5, "seen": 0}, {"id": 6, "seen": 1}, {"id": 0x12345, "seen": 0}]},
    {"count": 0, "client": 0x1111, "entries": [{"id": 5, "seen": 0}]},
    {"count": 0xFFFFFFFF, "client": 0x1111, "entries": [{"id": 5, "seen": 0}]},
    {"count": 2, "client": 0x2222, "entries": [{"id": 7, "seen": 2}, {"id": 8, "seen": 0}]},
    {"count": 1, "client": 0x3333, "entries": [{"id": 9, "seen": 0}]},
]


def make_case(rng):
    count = rng.choice([0, 1, 2, 3, 4])
    entries = [{"id": rng.randrange(1 << 32), "seen": rng.choice([0, 0, 1, 2])} for _ in range(max(count, 1))]
    return {"count": count, "client": rng.randrange(1 << 32), "entries": entries}


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", default=os.environ.get("D2_GAME_EXE", ""))
    ap.add_argument("--count", type=int, default=30)
    ap.add_argument("--seed", type=int, default=575)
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
    machine.hook(GET_CLIENT, on_client, 0)
    machine.hook(SET_BIT, on_set, 3)
    machine.hook(SEND, on_send, 0)
    results = []
    fails = []
    for idx, case in enumerate(cases):
        actual = run_case(machine, case)
        results.append(actual)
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
    print(f"PASS: quest_log_mark_seen ({len(cases)} cases, {len(MUTATIONS)} mutants)")


if __name__ == "__main__":
    main()
