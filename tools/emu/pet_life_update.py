# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00479010 (pet_life_update) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python pet_life_update.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_00479010

FUN_00479010 (0x00479010..0x0047907e, 111 bytes) applies a pet's life
packet. Fastcall with the pet id in ECX and the life in EDX, plus one
stack word (ret 4). It walks the client unit list DAT_007bb5bc through
+0x30 and stops when no node has the id at +8. The found node gets the
life at +0x1c and the zero-extended stack word at +0x10. When the node's
type +4 is 7 (a pet), the pet unit FUN_00463990(id, 1) is looked up and,
when found, its current life stat 6 is set with FUN_00627260(unit, 6,
max life * life / 100, 0), max life being FUN_00625d10(unit, 0). The
callees are stubbed and recorded.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
LIMIT = 8000
SEED = 661
NAME = "pet_life_update"

FUNC = 0x00479010
HEAD = 0x007BB5BC
UNIT_FIND = 0x00463990
MAX_LIFE = 0x00625D10
SET_STAT = 0x00627260
PET_TYPE = 7

RIG = None


class Rig:
    def __init__(self, machine):
        self.case = None
        self.unit = 0
        self.calls = []
        machine.hook(UNIT_FIND, self._find, 0)
        machine.hook(MAX_LIFE, self._max, 1)
        machine.hook(SET_STAT, self._set, 4)

    def _find(self, e):
        self.calls.append(("find", e.mu.reg_read(emu.UC_X86_REG_ECX), e.mu.reg_read(emu.UC_X86_REG_EDX)))
        return self.unit if self.case["unit"] else 0

    def _max(self, e):
        self.calls.append(("max", e.arg(0) == self.unit, e.arg(1)))
        return self.case["max"] & 0xFFFFFFFF

    def _set(self, e):
        self.calls.append(("set", e.arg(0) == self.unit, e.arg(1), e.arg(2), e.arg(3)))
        return 0


def setup(machine):
    global RIG
    RIG = Rig(machine)


def s32(v):
    v &= 0xFFFFFFFF
    return v - (1 << 32) if v & 0x80000000 else v


def run_case(machine, case):
    rig = RIG
    rig.case = case
    rig.calls = []
    nodes = [machine.alloc(0x40) for _ in case["nodes"]]
    for i, (ident, typ) in enumerate(case["nodes"]):
        machine.w32(nodes[i] + 8, ident)
        machine.w32(nodes[i] + 4, typ)
        machine.w32(nodes[i] + 0x10, 0xEEEEEEEE)
        machine.w32(nodes[i] + 0x1C, 0xEEEEEEEE)
        machine.w32(nodes[i] + 0x30, nodes[i + 1] if i + 1 < len(nodes) else 0)
    machine.w32(HEAD, nodes[0] if nodes and case["head"] else 0)
    rig.unit = machine.alloc(0x100)
    machine.call(FUNC, case["word"], ecx=case["id"], edx=case["life"] & 0xFFFFFFFF,
                 limit=LIMIT, require_return=True)
    after = []
    for i, _ in enumerate(case["nodes"]):
        after.append((machine.r32(nodes[i] + 0x10), machine.r32(nodes[i] + 0x1C)))
    return after, rig.calls


def model(case, pet_type=PET_TYPE, divisor=100):
    calls = []
    after = [(0xEEEEEEEE, 0xEEEEEEEE) for _ in case["nodes"]]
    if not case["head"] or not case["nodes"]:
        return after, calls
    for i, (ident, typ) in enumerate(case["nodes"]):
        if ident != case["id"]:
            continue
        after[i] = (case["word"] & 0xFFFF, case["life"] & 0xFFFFFFFF)
        if typ == pet_type:
            calls.append(("find", case["id"], 1))
            if case["unit"]:
                calls.append(("max", True, 0))
                prod = s32((s32(case["max"]) * s32(case["life"])) & 0xFFFFFFFF)
                value = int(prod / divisor) & 0xFFFFFFFF
                calls.append(("set", True, 6, value, 0))
        break
    return after, calls


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "type_6":
        return model(case, pet_type=6)
    if name == "divisor_99":
        return model(case, divisor=99)
    if name == "word_sign_extended":
        after, calls = model(case)
        w = case["word"] & 0xFFFF
        if w & 0x8000:
            after = [(a if a != w else w | 0xFFFF0000, b) for a, b in after]
        return after, calls
    if name == "life_written_to_0x10":
        after, calls = model(case)
        after = [(b, a) if (a, b) != (0xEEEEEEEE, 0xEEEEEEEE) else (a, b) for a, b in after]
        return after, calls
    raise ValueError(name)


MUTATIONS = {
    "type_6": "node type 6 treated as a pet",
    "divisor_99": "life scaled by 99",
    "word_sign_extended": "stack word sign-extended",
    "life_written_to_0x10": "life and word stored swapped",
}

FIXED_CASES = [
    {"head": 1, "nodes": [[5, 7]], "id": 5, "life": 50, "word": 0x1234, "unit": 1, "max": 200},
    {"head": 0, "nodes": [[5, 7]], "id": 5, "life": 50, "word": 0x1234, "unit": 1, "max": 200},
    {"head": 1, "nodes": [[4, 7], [5, 1]], "id": 5, "life": 50, "word": 0x8234, "unit": 1, "max": 200},
    {"head": 1, "nodes": [[4, 7], [5, 6]], "id": 5, "life": 50, "word": 1, "unit": 1, "max": 200},
    {"head": 1, "nodes": [[5, 7]], "id": 6, "life": 50, "word": 1, "unit": 1, "max": 200},
    {"head": 1, "nodes": [[5, 7]], "id": 5, "life": 50, "word": 1, "unit": 0, "max": 200},
    {"head": 1, "nodes": [[5, 7]], "id": 5, "life": -50, "word": 0xFFFF, "unit": 1, "max": 201},
    {"head": 1, "nodes": [[5, 7]], "id": 5, "life": 33, "word": 2, "unit": 1, "max": -300},
    {"head": 1, "nodes": [[1, 0], [2, 0], [5, 7]], "id": 5, "life": 100, "word": 3, "unit": 1, "max": 77},
]


def make_case(rng):
    n = rng.randrange(0, 4)
    nodes = [[rng.randrange(1, 6), rng.choice([0, 1, 6, 7, 7])] for _ in range(n)]
    return {"head": rng.choice([1, 1, 1, 0]), "nodes": nodes, "id": rng.randrange(1, 7),
            "life": rng.choice([0, 1, 33, 50, 100, -7, -50, rng.randrange(-1000, 1000)]),
            "word": rng.randrange(1 << 32), "unit": rng.choice([1, 1, 0]),
            "max": rng.choice([0, 77, 200, 201, -300, rng.randrange(-5000, 5000)])}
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
