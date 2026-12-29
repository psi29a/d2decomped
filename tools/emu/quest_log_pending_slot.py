# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_004a2c30 (quest_log_pending_slot) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python quest_log_pending_slot.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_004a2c30

FUN_004a2c30 (0x004a2c30..0x004a2c66, 55 bytes) takes a quest id in ECX and
returns nothing meaningful. It looks the id up in the 41-entry quest log
table of 16-byte records whose key dword is at 0x723f38 + 16 * i. For the
first matching entry it reads the byte at 0x723f32 + 16 * i (the slot) and
the byte at 0x723f33 + 16 * i (the act), and stores the slot as a dword at
DAT_007bf280 + 4 * act. An id that is not in the table changes nothing.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
LIMIT = 4000

FUNC = 0x004A2C30
KEY = 0x00723F38
SLOT = 0x00723F32
ACT = 0x00723F33
COUNT = 41
PENDING = 0x007BF280
SENT = 0x5A5A5A5A


def table(machine):
    rows = []
    for i in range(COUNT):
        rows.append((machine.r32(KEY + 16 * i), machine.read(SLOT + 16 * i, 1)[0],
                     machine.read(ACT + 16 * i, 1)[0]))
    return rows


def run_case(machine, case):
    ROWS["rows"] = table(machine)
    for a in range(8):
        machine.w32(PENDING + 4 * a, SENT)
    machine.call(FUNC, ecx=case["quest"], limit=LIMIT, require_return=True)
    return [machine.r32(PENDING + 4 * a) for a in range(8)], table(machine)


def model(case, rows, last=False, swap=False, as_byte=False):
    out = [SENT] * 8
    hits = [r for r in rows if r[0] == case["quest"]]
    if hits:
        slot, act = (hits[-1] if last else hits[0])[1:]
        if swap:
            slot, act = act, slot
        if act < 8:
            out[act] = slot
    return out, rows


ROWS = {}


def predict(case):
    return model(case, ROWS["rows"])


def mutated_predict(name, case):
    rows = ROWS["rows"]
    if name == "last_match":
        return model(case, rows, last=True)
    if name == "swap_slot_act":
        return model(case, rows, swap=True)
    if name == "never_store":
        return [SENT] * 8, rows
    if name == "off_by_one_key":
        shifted = [(r[0] + 1, r[1], r[2]) for r in rows]
        out, _ = model(case, shifted)
        return out, rows
    raise ValueError(name)


MUTATIONS = {
    "last_match": "last matching entry used instead of the first",
    "swap_slot_act": "slot and act bytes swapped",
    "never_store": "pending slot never stored",
    "off_by_one_key": "keys compared off by one",
}

FIXED_CASES = [{"quest": q} for q in [37, 1, 2, 8, 15, 22, 30, 36, 0, 99, 25, 0xFFFFFFFF]]


def make_case(rng):
    return {"quest": rng.choice([rng.randrange(0, 40), 37, rng.randrange(1 << 32)])}

def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", default=os.environ.get("D2_GAME_EXE", ""))
    ap.add_argument("--count", type=int, default=30)
    ap.add_argument("--seed", type=int, default=546)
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
    print(f"PASS: quest_log_pending_slot ({len(cases)} cases, {len(MUTATIONS)} mutants)")


if __name__ == "__main__":
    main()
