# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0055d670 (paired_slots_conflict) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python paired_slots_conflict.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_0055d670

FUN_0055d670 (0x0055d670..0x0055d701, 146 bytes) compares two arrays of
slot flags, EAX and ECX, and answers 1 when the two sets conflict. It
answers 1 when [eax] and [ecx+8], [eax+8] and [ecx], [eax+4] and [ecx+0xc]
or [eax+0xc] and [ecx+4] are both non-zero. With ESI = [eax+0x14] and
EDX = [ecx+0x14], it answers 1 when ESI and [ecx+0x10] are set and
[eax+0x18] is 0, or EDX and [eax+0x10] are set and [ecx+0x18] is 0, or
ESI, EDX, [eax+0x1c] and [ecx+0x1c] are set and both +0x18 are 0. It
answers 1 when [eax+0x24] and [ecx+0x24] are both non-zero, else 0.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
LIMIT = 4000
SEED = 734
NAME = "paired_slots_conflict"

FUNC = 0x0055D670
SLOTS = (0x00, 0x04, 0x08, 0x0C, 0x10, 0x14, 0x18, 0x1C, 0x24)


class Rig:
    def __init__(self, machine):
        self.machine = machine
        self.case = None
        self.left = machine.alloc(0x30)
        self.right = machine.alloc(0x30)

    def reset(self, case):
        self.case = case


RIG = None


def setup(machine):
    global RIG
    RIG = Rig(machine)


def run_case(machine, case):
    rig = RIG
    rig.reset(case)
    for off in SLOTS:
        machine.w32(rig.left + off, case["a"][str(off)])
        machine.w32(rig.right + off, case["b"][str(off)])
    answer = machine.call(FUNC, limit=LIMIT, require_return=True, ecx=rig.right, regs={"eax": rig.left})
    return answer


def setup_call_note():
    return None


def model(case, swap_pairs=False, ignore_block=False):
    a = {int(k): v for k, v in case["a"].items()}
    b = {int(k): v for k, v in case["b"].items()}
    if swap_pairs:
        a, b = b, a
    if (a[0] and b[8]) or (a[8] and b[0]) or (a[4] and b[0xC]) or (a[0xC] and b[4]):
        return 1
    if a[0x14] and a[0x18] == 0 and b[0x10]:
        return 1
    if b[0x14] and b[0x18] == 0 and a[0x10]:
        return 1
    if not ignore_block and a[0x14] and a[0x18] == 0 and b[0x14] and b[0x18] == 0 and a[0x1C] and b[0x1C]:
        return 1
    if a[0x24] and b[0x24]:
        return 1
    return 0


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "sides_swapped_pairs":
        a = {int(k): v for k, v in case["a"].items()}
        b = {int(k): v for k, v in case["b"].items()}
        if (a[0] and b[0]) or (a[8] and b[8]):
            return 1
        return model(case)
    if name == "block_ignored":
        return model(case, ignore_block=True)
    if name == "shield_block_ignored":
        alt = {"a": dict(case["a"]), "b": dict(case["b"])}
        alt["a"]["24"] = 0
        return model(alt)
    if name == "two_hand_flag_ignored":
        alt = {"a": dict(case["a"]), "b": dict(case["b"])}
        alt["a"]["24"] = case["a"]["24"]
        alt["a"]["16"] = 0
        alt["b"]["24"] = case["b"]["24"]
        alt["a"]["18"] = 0
        alt["b"]["18"] = 0
        return model(alt)
    raise ValueError(name)


MUTATIONS = {
    "sides_swapped_pairs": "same-index slots compared instead of paired slots",
    "block_ignored": "two one-hand items with +0x1c not treated as a conflict",
    "shield_block_ignored": "+0x24 pair ignored",
    "two_hand_flag_ignored": "+0x18 flags ignored",
}


def flags(**kw):
    out = {str(off): 0 for off in SLOTS}
    for k, v in kw.items():
        out[str(int(k[1:], 16))] = v
    return out


def case(a, b):
    return {"a": a, "b": b}


FIXED_CASES = [
    case(flags(), flags()),
    case(flags(x0=1), flags(x8=1)),
    case(flags(x8=1), flags(x0=1)),
    case(flags(x4=1), flags(xc=1)),
    case(flags(xc=1), flags(x4=1)),
    case(flags(x0=1), flags(x0=1)),
    case(flags(x14=1), flags(x10=1)),
    case(flags(x14=1, x18=1), flags(x10=1)),
    case(flags(x10=1), flags(x14=1)),
    case(flags(x10=1), flags(x14=1, x18=1)),
    case(flags(x14=1, x1c=1), flags(x14=1, x1c=1)),
    case(flags(x14=1, x1c=1), flags(x14=1)),
    case(flags(x24=1), flags(x24=1)),
    case(flags(x24=1), flags()),
]


def make_case(rng):
    def side():
        return {str(off): rng.choice([0, 0, 1]) for off in SLOTS}
    return {"a": side(), "b": side()}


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
            if not any(mutated_predict(mname, case) != actual
                       for case, actual in zip(cases, results, strict=True)):
                fails.append(f"mutant escaped: {mname} ({desc})")

    if fails:
        for line in fails:
            print("FAIL:", line)
        raise SystemExit(1)
    print(f"PASS: {NAME} ({len(cases)} cases, {len(MUTATIONS)} mutants)")


if __name__ == "__main__":
    main()
