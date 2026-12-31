# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_004a6d50 (level_up_buttons_latch) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python level_up_buttons_latch.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_004a6d50

FUN_004a6d50 (0x004a6d50..0x004a6d98, 73 bytes) takes one stack word, the
panel state (ret 4), and returns a byte in AL. It answers 1 when the panel
state is 3, or when UI flag FUN_004538d0(4) or FUN_004538d0(0xc) is set;
otherwise, when UI flag FUN_004538d0(0x16) is set and FUN_004538d0(1) is set
it answers 1, and 0 in the other cases. Only AL is written, so the upper
bits of EAX keep the last UI flag read.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
LIMIT = 2000
SEED = 578
NAME = "level_up_buttons_latch"

FUNC = 0x004A6D50
UI_FLAGS = 0x007A27C0


def setup(machine):
    pass


def run_case(machine, case):
    for idx, v in case["flags"].items():
        machine.w32(UI_FLAGS + 4 * int(idx), v)
    return machine.call(FUNC, case["state"], limit=LIMIT, require_return=True)


def model(case, both=3, a=4, b=0xC, party=0x16, one=1):
    f = {int(k): v for k, v in case["flags"].items()}
    if case["state"] == both:
        return 1
    # MOV AL, 1 / XOR AL, AL only change the low byte, so the last flag read stays in the upper bits.
    if f[a]:
        return (f[a] & ~0xFF) | 1
    if f[b]:
        return (f[b] & ~0xFF) | 1
    if f[party]:
        if f[one]:
            return (f[one] & ~0xFF) | 1
        return f[one] & ~0xFF
    return f[party] & ~0xFF


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "both_is_2":
        return model(case, both=2)
    if name == "flag_5":
        return model(case, a=5)
    if name == "flag_0d":
        return model(case, b=0xD)
    if name == "party_ignored":
        return model(case, party=1)
    if name == "flag_2":
        return model(case, one=2)
    raise ValueError(name)


MUTATIONS = {
    "both_is_2": "panel state 2 taken as both panels open",
    "flag_5": "UI flag 5 read instead of 4",
    "flag_0d": "UI flag 0xd read instead of 0xc",
    "party_ignored": "UI flag 0x16 not required",
    "flag_2": "UI flag 2 read instead of 1",
}


def flags(f4=0, f12=0, f22=0, f1=0, f2=0, f5=0, f13=0):
    return {"1": f1, "2": f2, "4": f4, "5": f5, "12": f12, "13": f13, "22": f22}


FIXED_CASES = [
    {"state": 3, "flags": flags()},
    {"state": 0, "flags": flags(f4=1)},
    {"state": 1, "flags": flags(f12=1)},
    {"state": 2, "flags": flags(f22=1, f1=1)},
    {"state": 2, "flags": flags(f22=1)},
    {"state": 2, "flags": flags(f1=1)},
    {"state": 0, "flags": flags(f2=1, f5=1, f13=1)},
    {"state": 4, "flags": flags(f4=0x100)},
]


def make_case(rng):
    return {"state": rng.randrange(0, 5),
            "flags": flags(f4=rng.choice([0, 0, 1]), f12=rng.choice([0, 0, 1]), f22=rng.choice([0, 1]),
                           f1=rng.choice([0, 1]), f2=rng.choice([0, 1]), f5=rng.choice([0, 1]),
                           f13=rng.choice([0, 1]))}


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", default=os.environ.get("D2_GAME_EXE", ""))
    ap.add_argument("--count", type=int, default=30)
    ap.add_argument("--seed", type=int, default=SEED)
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
    print(f"PASS: {NAME} ({len(cases)} cases, {len(MUTATIONS)} mutants)")


if __name__ == "__main__":
    main()
