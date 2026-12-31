# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0063cb00 (inventory_room_test) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python inventory_room_test.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_0063cb00

FUN_0063cb00 (0x0063cb00..0x0063cb64, 101 bytes) takes four stack words
(ret 0x10): an inventory, an item, a page and a fourth word. It answers 0
when the inventory is null or its first dword is not 0x01020304, when the
page is above 0xc (unsigned), when FUN_0063add0 (EAX 0, EDI inventory, stack
0x74479c) answers null, when the page's entry [[answer+0xc] + 4 * page] is
null, or when the item is null. Otherwise it answers 1 when
FUN_0063b850(inventory, entry, fourth, &[ebp+0x10], &[ebp+8], 0) is non-zero,
else 0.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_EDI

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
LIMIT = 2000
SEED = 640
NAME = "inventory_room_test"

FUNC = 0x0063CB00
GRID_LOOKUP = 0x0063ADD0
PLACE_TEST = 0x0063B850


class Rig:
    def __init__(self, machine):
        self.machine = machine
        self.case = None
        self.calls = []
        self.inv = 0
        self.item = 0
        self.grid = machine.alloc(0x20)
        self.entries = machine.alloc(0x40)
        self.pages = [machine.alloc(0x10) for _ in range(16)]
        machine.hook(GRID_LOOKUP, self._grid, 1)
        machine.hook(PLACE_TEST, self._place, 6)

    def _grid(self, engine):
        self.calls.append(("grid", engine.mu.reg_read(UC_X86_REG_EAX), engine.mu.reg_read(UC_X86_REG_EDI) == self.inv,
                           engine.arg(0)))
        return 0 if self.case["null_grid"] else self.grid

    def _place(self, engine):
        page_slot = engine.arg(3)
        inv_slot = engine.arg(4)
        self.calls.append(("place", engine.arg(0) == self.inv, engine.arg(1) == self.pages[self.case["page"]],
                           engine.arg(2),
                           page_slot == inv_slot + 8,
                           self.machine.r32(page_slot) == self.case["page"],
                           self.machine.r32(inv_slot) == self.inv,
                           engine.arg(5)))
        return self.case["place"]


RIG = None


def setup(machine):
    global RIG
    RIG = Rig(machine)


def run_case(machine, case):
    rig = RIG
    rig.case = case
    rig.calls = []
    rig.inv = machine.alloc(0x40)
    rig.item = machine.alloc(0x20)
    machine.w32(rig.inv, case["magic"])
    machine.w32(rig.grid + 0xC, rig.entries)
    for index in range(16):
        machine.w32(rig.entries + 4 * index, 0 if index in case["null_pages"] else rig.pages[index])
    answer = machine.call(FUNC, 0 if case["null_inv"] else rig.inv, 0 if case["null_item"] else rig.item,
                          case["page"], case["fourth"], limit=LIMIT, require_return=True)
    return answer, rig.calls


def model(case, max_page=0xC, magic=0x01020304):
    calls = []
    if case["null_inv"] or case["magic"] != magic:
        return 0, calls
    if case["page"] > max_page:
        return 0, calls
    calls.append(("grid", 0, True, 0x74479C))
    if case["null_grid"] or case["page"] in case["null_pages"] or case["null_item"]:
        return 0, calls
    calls.append(("place", True, True, case["fourth"], True, True, True, 0))
    return (1 if case["place"] != 0 else 0), calls


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "max_page_d":
        return model(case, max_page=0xD)
    if name == "magic_off":
        return model(case, magic=0x01020305)
    if name == "place_inverted":
        answer, calls = model(case)
        if calls and calls[-1][0] == "place":
            return (0 if case["place"] != 0 else 1), calls
        return answer, calls
    if name == "item_unchecked":
        altered = dict(case)
        altered["null_item"] = False
        return model(altered)
    if name == "slot_address":
        answer, calls = model(case)
        calls = [c[:2] + (False,) + c[3:] if c[0] == "place" else c for c in calls]
        return answer, calls
    raise ValueError(name)


MUTATIONS = {
    "max_page_d": "page 0xd accepted",
    "magic_off": "inventory signature not checked",
    "place_inverted": "answer inverted from the placement test",
    "item_unchecked": "null item not rejected",
    "slot_address": "address of the grid slot passed instead of the stored page pointer",
}

FIXED_CASES = [
    {"null_inv": True, "magic": 0x01020304, "page": 0, "null_grid": False, "null_pages": [], "null_item": False,
     "place": 1, "fourth": 9},
    {"null_inv": False, "magic": 0x01020305, "page": 0, "null_grid": False, "null_pages": [], "null_item": False,
     "place": 1, "fourth": 9},
    {"null_inv": False, "magic": 0x01020304, "page": 0xD, "null_grid": False, "null_pages": [], "null_item": False,
     "place": 1, "fourth": 9},
    {"null_inv": False, "magic": 0x01020304, "page": 0xC, "null_grid": False, "null_pages": [], "null_item": False,
     "place": 1, "fourth": 9},
    {"null_inv": False, "magic": 0x01020304, "page": 3, "null_grid": True, "null_pages": [], "null_item": False,
     "place": 1, "fourth": 9},
    {"null_inv": False, "magic": 0x01020304, "page": 3, "null_grid": False, "null_pages": [3], "null_item": False,
     "place": 1, "fourth": 9},
    {"null_inv": False, "magic": 0x01020304, "page": 3, "null_grid": False, "null_pages": [], "null_item": True,
     "place": 1, "fourth": 9},
    {"null_inv": False, "magic": 0x01020304, "page": 3, "null_grid": False, "null_pages": [], "null_item": False,
     "place": 0, "fourth": 4},
    {"null_inv": False, "magic": 0x01020304, "page": 3, "null_grid": False, "null_pages": [], "null_item": False,
     "place": 7, "fourth": 4},
    {"null_inv": False, "magic": 0x01020304, "page": 0xFFFFFFFF, "null_grid": False, "null_pages": [],
     "null_item": False, "place": 1, "fourth": 4},
]


def make_case(rng):
    return {"null_inv": rng.random() < 0.1, "magic": rng.choice([0x01020304] * 5 + [0x01020305, 0]),
            "page": rng.choice([0, 1, 3, 5, 0xB, 0xC, 0xD, 0x20]), "null_grid": rng.random() < 0.1,
            "null_pages": rng.choice([[], [], [3], [0xC], [1, 5]]), "null_item": rng.random() < 0.15,
            "place": rng.choice([0, 1, 2]), "fourth": rng.randrange(0, 100)}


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
