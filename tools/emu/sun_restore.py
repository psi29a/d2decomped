# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0061c4d0 (sun_restore) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python sun_restore.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_0061c4d0

FUN_0061c4d0 (0x0061c4d0..0x0061c52b, 92 bytes) restores the sun for the
Tainted Sun quest: one stack argument (ret 4), a room. It takes the room's
record with FUN_0061aa60 (ECX the room), sets its +0x2c to 0 and its +0x28 to
the dword at 0x007443e4, takes it again and sets +0 to 2, +8 to 0 and +4 to
the dword at 0x0074440c. It calls FUN_006427f0(0) and FUN_0061bb80(ECX 0),
then sets the record's +0x30 to 0. The two callees are stubbed and recorded;
FUN_0061aa60 runs.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDI

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
LIMIT = 4000

FUNC = 0x0061C4D0
LEVEL_ACT = 0x006427F0
SUN = 0x0061BB80
G_A = 0x007443E4
G_B = 0x0074440C

CALLS = []


def on_act(e):
    CALLS.append(("act", e.arg(0)))
    return 3


def on_sun(e):
    CALLS.append(("sun", e.mu.reg_read(UC_X86_REG_ECX), e.mu.reg_read(UC_X86_REG_EDI)))
    return 0


def setup(machine):
    machine.hook(LEVEL_ACT, on_act, 1)
    machine.hook(SUN, on_sun, 0)


OFFS = (0x00, 0x04, 0x08, 0x28, 0x2C, 0x30)


def run_case(machine, case):
    CALLS.clear()
    room = machine.alloc(0x10)
    rec = machine.alloc(0x40)
    machine.w32(room + 4, rec)
    for off, v in zip(OFFS, case["vals"], strict=True):
        machine.w32(rec + off, v)
    machine.w32(G_A, case["a"])
    machine.w32(G_B, case["b"])
    machine.call(FUNC, room, limit=LIMIT, require_return=True)
    return tuple(machine.r32(rec + off) for off in OFFS), list(CALLS)


def model(case, kind=2, act_arg=0, sun_ecx=0):
    after = (kind, case["b"], 0, case["a"], 0, 0)
    calls = [("act", act_arg), ("sun", sun_ecx, 3)]
    return after, calls


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "kind_1":
        return model(case, kind=1)
    if name == "act_arg_1":
        return model(case, act_arg=1)
    if name == "globals_swapped":
        return model(dict(case, a=case["b"], b=case["a"]))
    if name == "sun_ecx_1":
        return model(case, sun_ecx=1)
    raise ValueError(name)


MUTATIONS = {
    "kind_1": "record +0 set to 1",
    "act_arg_1": "FUN_006427f0 called with 1",
    "globals_swapped": "the two globals stored swapped",
    "sun_ecx_1": "FUN_0061bb80 called with ECX 1",
}

FIXED_CASES = [
    {"vals": [9, 9, 9, 9, 9, 9], "a": 0x1111, "b": 0x2222},
    {"vals": [0, 0, 0, 0, 0, 0], "a": 0, "b": 0xFFFFFFFF},
    {"vals": [1, 2, 3, 4, 5, 6], "a": 0xABCDEF01, "b": 7},
]


def make_case(rng):
    return {"vals": [rng.randrange(1 << 32) for _ in OFFS],
            "a": rng.randrange(1 << 32), "b": rng.randrange(1 << 32)}


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", default=os.environ.get("D2_GAME_EXE", ""))
    ap.add_argument("--count", type=int, default=30)
    ap.add_argument("--seed", type=int, default=614)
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
    print(f"PASS: sun_restore ({len(cases)} cases, {len(MUTATIONS)} mutants)")


if __name__ == "__main__":
    main()
