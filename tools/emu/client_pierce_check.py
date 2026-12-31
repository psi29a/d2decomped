# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_004cd310 (client_pierce_check) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python client_pierce_check.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_004cd310

FUN_004cd310 (0x004cd310..0x004cd373, 100 bytes) is the client's pierce
check, ESI the missile. It gets the missile's Missiles.txt row index from
FUN_0064a3e0, whose stack argument is the ESI this function pushes, and uses
row pointer 0 when the index is negative or not below the row count at
[0x744304] + 0xb6c; otherwise the row is [0x744304] + 0xb64 + index * 0x1a4.
When the row's byte +4 has a bit of the mask DAT_006ce270 and
FUN_00625480(missile, 0x148, 0) is nonzero, it calls FUN_00627260(missile,
0x148, n - 1, 0) and returns 2; otherwise it returns 3. The callees are
stubbed and recorded.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
LIMIT = 4000

FUNC = 0x004CD310
ROW_INDEX = 0x0064A3E0
GET_STAT = 0x00625480
SET_STAT = 0x00627260
DATA = 0x00744304
MASK = 0x006CE270
ROW_SIZE = 0x1A4

STATE = {}
CALLS = []


def on_index(e):
    CALLS.append(("index", e.arg(0)))
    return STATE["idx"] & 0xFFFFFFFF


def on_get(e):
    CALLS.append(("get", e.arg(0), e.arg(1), e.arg(2)))
    return STATE["n"] & 0xFFFFFFFF


def on_set(e):
    CALLS.append(("set", e.arg(0), e.arg(1), e.arg(2), e.arg(3)))
    return 0


def setup(machine):
    machine.mu.mem_map(0, 0x1000)
    machine.hook(ROW_INDEX, on_index, 1)
    machine.hook(GET_STAT, on_get, 3)
    machine.hook(SET_STAT, on_set, 4)


def run_case(machine, case):
    CALLS.clear()
    missile = machine.alloc(0x10)
    data = machine.alloc(0xC00)
    rows = machine.alloc(ROW_SIZE * 4 + 0x10)
    machine.w32(DATA, data)
    machine.w32(data + 0xB64, rows)
    machine.w32(data + 0xB6C, case["count"])
    for i in range(4):
        machine.mu.mem_write(rows + ROW_SIZE * i + 4, bytes([case["flags"][i]]))
    machine.mu.mem_write(MASK, bytes([case["mask"]]))
    STATE["idx"] = case["idx"]
    STATE["n"] = case["n"]
    eax = machine.call(FUNC, limit=LIMIT, require_return=True, regs={"esi": missile})
    case["_m"] = missile
    return eax, list(CALLS)


def signed(v):
    v &= 0xFFFFFFFF
    return v - (1 << 32) if v & 0x80000000 else v


def model(case, stat=0x148, miss=3, hit=2):
    missile = case["_m"]
    calls = [("index", missile)]
    idx = signed(case["idx"])
    if idx < 0 or idx >= signed(case["count"]):
        flags = 0
    else:
        flags = case["flags"][idx]
    if flags & case["mask"]:
        calls.append(("get", missile, stat, 0))
        n = case["n"] & 0xFFFFFFFF
        if n != 0:
            calls.append(("set", missile, stat, (n - 1) & 0xFFFFFFFF, 0))
            return hit, calls
    return miss, calls


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "stat_147":
        return model(case, stat=0x147)
    if name == "returns_swapped":
        return model(case, miss=2, hit=3)
    if name == "no_decrement":
        eax, calls = model(case)
        calls = [c if c[0] != "set" else c[:3] + ((c[3] + 1) & 0xFFFFFFFF, c[4]) for c in calls]
        return eax, calls
    if name == "mask_ignored":
        return model(dict(case, mask=0xFF))
    raise ValueError(name)


MUTATIONS = {
    "stat_147": "stat 0x147 read",
    "returns_swapped": "returns 2 and 3 swapped",
    "no_decrement": "pierce count stored unchanged",
    "mask_ignored": "pierce mask ignored",
}

FIXED_CASES = [
    {"idx": 1, "count": 4, "flags": [0, 4, 0, 0], "mask": 4, "n": 3},
    {"idx": 1, "count": 4, "flags": [0, 4, 0, 0], "mask": 4, "n": 0},
    {"idx": 1, "count": 4, "flags": [0, 4, 0, 0], "mask": 1, "n": 3},
    {"idx": 0, "count": 4, "flags": [4, 0, 0, 0], "mask": 4, "n": 1},
    {"idx": -1, "count": 4, "flags": [4, 4, 4, 4], "mask": 4, "n": 3},
    {"idx": 4, "count": 4, "flags": [4, 4, 4, 4], "mask": 4, "n": 3},
]


def make_case(rng):
    return {"idx": rng.choice([-1, 0, 1, 2, 3, 4, 5]), "count": 4,
            "flags": [rng.choice([0, 1, 4, 5, 0xFF]) for _ in range(4)],
            "mask": rng.choice([0, 1, 4]), "n": rng.choice([0, 1, 2, 5])}


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", default=os.environ.get("D2_GAME_EXE", ""))
    ap.add_argument("--count", type=int, default=30)
    ap.add_argument("--seed", type=int, default=635)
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
    print(f"PASS: client_pierce_check ({len(cases)} cases, {len(MUTATIONS)} mutants)")


if __name__ == "__main__":
    main()
