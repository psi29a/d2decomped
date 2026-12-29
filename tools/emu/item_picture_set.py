# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00557a70 (item_picture_set) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python item_picture_set.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_00557a70

FUN_00557a70 (0x00557a70..0x00557aa2, 51 bytes) takes the item unit in ESI
and returns nothing meaningful. It asks FUN_0062e8d0 for the item's VarInvGfx
picture count (ItemTypes +0x23) and, when that byte is nonzero, asks again,
draws FUN_00472280(seed at item +0x20, base 0, count) and stores the low byte
of the draw with FUN_00628420(item, draw) as the picture at item data +0x49.
The stored byte is read back from a local whose upper three bytes the
function never writes, so only its low byte is compared.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
LIMIT = 2000

FUNC = 0x00557A70
GFX_COUNT = 0x0062E8D0
SEED_ROLL = 0x00472280
SET_PICTURE = 0x00628420


class Rig:
    def __init__(self, machine, counts, roll):
        self.reset(counts, roll)
        machine.hook(GFX_COUNT, self._on_count, 1)
        machine.hook(SEED_ROLL, self._on_roll, 1)
        machine.hook(SET_PICTURE, self._on_set, 2)

    def reset(self, counts, roll):
        self.calls = []
        self.counts = list(counts)
        self.roll = roll

    def _on_count(self, e):
        self.calls.append(("gfx_count", e.arg(0)))
        return self.counts.pop(0) if self.counts else 0

    def _on_roll(self, e):
        self.calls.append(("seed_roll", e.mu.reg_read(UC_X86_REG_ECX), e.mu.reg_read(UC_X86_REG_EDX), e.arg(0)))
        return self.roll

    def _on_set(self, e):
        self.calls.append(("set_picture", e.arg(0), e.arg(1) & 0xFF))
        return 0


def run_case(machine, case):
    item = machine.alloc(0x40)
    rig = getattr(machine, "_oracle_rig", None)
    if rig is None:
        rig = Rig(machine, case["counts"], case["roll"])
        machine._oracle_rig = rig
    else:
        rig.reset(case["counts"], case["roll"])
    machine.call(FUNC, limit=LIMIT, require_return=True, regs={"esi": item})
    return [(c[0],) + tuple("item" if v == item else ("seed" if v == item + 0x20 else v) for v in c[1:])
            for c in rig.calls]


def model(case, second=True, base=0, mask=True, store=True, gate=True):
    counts = list(case["counts"])
    calls = [("gfx_count", "item")]
    first = counts.pop(0) if counts else 0
    if (first & 0xFF) != 0 or not gate:
        if second:
            calls.append(("gfx_count", "item"))
            count = counts.pop(0) if counts else 0
        else:
            count = first
        calls.append(("seed_roll", "seed", base, count & 0xFF if mask else count))
        if store:
            calls.append(("set_picture", "item", case["roll"] & 0xFF))
    return calls


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "no_gate":
        return model(case, gate=False)
    if name == "one_query":
        return model(case, second=False)
    if name == "base_one":
        return model(case, base=1)
    if name == "no_store":
        return model(case, store=False)
    if name == "full_count":
        return model(case, mask=False)
    raise ValueError(name)


MUTATIONS = {
    "no_gate": "zero VarInvGfx still draws a picture",
    "one_query": "second FUN_0062e8d0 query skipped",
    "base_one": "FUN_00472280 base is 1 instead of 0",
    "no_store": "FUN_00628420 never stores the picture",
    "full_count": "count passed without movzx",
}

FIXED_CASES = [
    {"counts": [0, 3], "roll": 5},
    {"counts": [1, 1], "roll": 0},
    {"counts": [3, 4], "roll": 0x1A7},
    {"counts": [0x100, 2], "roll": 9},
    {"counts": [2, 0x105], "roll": 0xFF},
    {"counts": [7, 7], "roll": 0x12345603},
]


def make_case(rng):
    pick = [0, 0, 1, 2, 3, 5, 0x100, 0x201]
    return {"counts": [rng.choice(pick), rng.choice(pick)], "roll": rng.randrange(1 << 32)}

def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", default=os.environ.get("D2_GAME_EXE", ""))
    ap.add_argument("--count", type=int, default=30)
    ap.add_argument("--seed", type=int, default=537)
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
    print(f"PASS: item_picture_set ({len(cases)} cases, {len(MUTATIONS)} mutants)")


if __name__ == "__main__":
    main()
