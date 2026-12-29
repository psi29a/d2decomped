# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00557250 (item_affixes_clear) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python item_affixes_clear.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_00557250

FUN_00557250 (0x00557250..0x00557290, 65 bytes): EDI points at the item
unit pointer. For i = 0, 1, 2 it calls FUN_00627ef0(item, 0, i) and
FUN_00627fb0(item, 0, i), then FUN_00628010(item, 0), FUN_00628070(item, 0)
and FUN_00629df0(item, -1). The callees are stubbed and their arguments
recorded.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x00557250
LIMIT = 2000
M32 = 0xFFFFFFFF

CALLEES = {
    0x00627EF0: ("prefix", 3),
    0x00627FB0: ("suffix", 3),
    0x00628010: ("rare_a", 2),
    0x00628070: ("rare_b", 2),
    0x00629DF0: ("set_id", 2),
}
CALLS = []


def make_hook(label, nargs):
    def hook(e):
        CALLS.append((label, tuple(e.arg(i) for i in range(nargs))))
        return 0
    return hook


def run_case(machine, case):
    CALLS.clear()
    holder = machine.alloc(4)
    machine.w32(holder, case["item"])
    machine.call(FUNC, regs={"edi": holder}, limit=LIMIT, require_return=True)
    return list(CALLS)


def model(case, rounds=3, last=-1, clear=0, order_swapped=False):
    item = case["item"]
    calls = []
    for i in range(rounds):
        pair = [("prefix", (item, clear, i)), ("suffix", (item, clear, i))]
        if order_swapped:
            pair.reverse()
        calls += pair
    calls.append(("rare_a", (item, clear)))
    calls.append(("rare_b", (item, clear)))
    calls.append(("set_id", (item, last & M32)))
    return calls


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "two_rounds":
        return model(case, rounds=2)
    if name == "set_id_zero":
        return model(case, last=0)
    if name == "clear_one":
        return model(case, clear=1)
    if name == "pair_swapped":
        return model(case, order_swapped=True)
    if name == "skip_rare":
        return [c for c in model(case) if c[0] not in ("rare_a", "rare_b")]
    raise ValueError(name)


MUTATIONS = {
    "two_rounds": "only slots 0 and 1 cleared",
    "set_id_zero": "the set or unique id set to 0 instead of -1",
    "clear_one": "the cleared value 1 instead of 0",
    "pair_swapped": "suffix cleared before prefix",
    "skip_rare": "the two rare name clears skipped",
}

FIXED_CASES = [
    {"item": 0x12340000},
    {"item": 0x0BAD0000},
    {"item": 0xFFFFFFFF},
]


def make_case(rng):
    return {"item": rng.randrange(1 << 32)}


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", default=os.environ.get("D2_GAME_EXE", ""))
    ap.add_argument("--count", type=int, default=30)
    ap.add_argument("--seed", type=int, default=564)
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
    for addr, (label, nargs) in CALLEES.items():
        machine.hook(addr, make_hook(label, nargs), nargs)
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
    print(f"PASS: item_affixes_clear ({len(cases)} cases, {len(MUTATIONS)} mutants)")


if __name__ == "__main__":
    main()
