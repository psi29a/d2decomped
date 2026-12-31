# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_006195a0 (warp_tile_unit) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python warp_tile_unit.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_006195a0

FUN_006195a0 (0x006195a0..0x00619610, 113 bytes) finds the warp tile unit on
the other side of a warp: three stack words (ret 0xc), the tile unit's room,
its class and an output pointer. It asks FUN_0066ab00(room +0x10, class,
&linked class, &record) for the room on the other side, then walks that
room's unit list (+0x74, next +0xe8) for the first tile unit (type 5) whose
class (+4) is the linked class. It stores the record in *out and answers the
tile unit, or 0 when none matches. FUN_0066ab00 is stubbed and recorded.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EBP

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
LIMIT = 4000
SEED = 677
NAME = "warp_tile_unit"

FUNC = 0x006195A0
OTHER_SIDE = 0x0066AB00
TILE = 5

STATE = {}
CALLS = []


def on_other(e):
    ebp = e.mu.reg_read(UC_X86_REG_EBP)
    first = "room argument" if e.arg(0) == ebp + 8 else e.arg(0)
    second = "class argument" if e.arg(1) == ebp + 0xC else e.arg(1)
    CALLS.append(("other", e.mu.reg_read(UC_X86_REG_ECX) == STATE["links"],
                  e.mu.reg_read(UC_X86_REG_EDX) == STATE["cls"], first, second))
    e.w32(e.arg(0), STATE["linked"])
    e.w32(e.arg(1), STATE["record"])
    return STATE["other"]


def setup(machine):
    machine.hook(OTHER_SIDE, on_other, 2)


def run_case(machine, case):
    CALLS.clear()
    room = machine.alloc(0x80)
    links = machine.alloc(0x60)
    machine.w32(room + 0x10, links)
    other = machine.alloc(0x80)
    record = machine.alloc(0x10)
    out = machine.alloc(4)
    machine.w32(out, 0xDEADBEEF)
    units = [machine.alloc(0x100) for _ in case["units"]]
    for i, (kind, cls) in enumerate(case["units"]):
        machine.w32(units[i], kind)
        machine.w32(units[i] + 4, cls)
        machine.w32(units[i] + 0xE8, units[i + 1] if i + 1 < len(units) else 0)
    machine.w32(other + 0x74, units[0] if units else 0)
    STATE.update(links=links, cls=case["cls"], linked=case["linked"], record=record, other=other)
    answer = machine.call(FUNC, room, case["cls"], out, limit=LIMIT, require_return=True)
    found = None
    if answer != 0:
        found = units.index(answer) if answer in units else "unknown"
    value = machine.r32(out)
    return found, "record" if value == record else value, list(CALLS)


def model(case, tile=TILE, by_argument=False, store=True, last=False):
    calls = [("other", True, True, "room argument", "class argument")]
    want = case["cls"] if by_argument else case["linked"]
    found = None
    for i, (kind, cls) in enumerate(case["units"]):
        if kind == tile and cls == want:
            found = i
            if not last:
                break
    return found, "record" if store else 0xDEADBEEF, calls


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "tile_type_4":
        return model(case, tile=4)
    if name == "class_is_argument":
        return model(case, by_argument=True)
    if name == "no_store":
        return model(case, store=False)
    if name == "last_match":
        return model(case, last=True)
    raise ValueError(name)


MUTATIONS = {
    "tile_type_4": "units of type 4 matched instead of tile units (type 5)",
    "class_is_argument": "compared with the given class instead of the linked class",
    "no_store": "record not stored in *out",
    "last_match": "last matching tile unit returned instead of the first",
}

FIXED_CASES = [
    {"cls": 3, "linked": 7, "units": []},
    {"cls": 3, "linked": 7, "units": [(5, 7)]},
    {"cls": 3, "linked": 7, "units": [(5, 3)]},
    {"cls": 3, "linked": 3, "units": [(5, 3)]},
    {"cls": 3, "linked": 7, "units": [(4, 7), (1, 7), (5, 7)]},
    {"cls": 3, "linked": 7, "units": [(5, 7), (5, 7)]},
    {"cls": 3, "linked": 7, "units": [(5, 6), (4, 7)]},
    {"cls": 0, "linked": 0, "units": [(5, 0), (5, 1)]},
]


def make_case(rng):
    return {"cls": rng.randrange(0, 4), "linked": rng.randrange(0, 4),
            "units": [(rng.choice([5, 5, 4, 1]), rng.randrange(0, 4)) for _ in range(rng.randrange(0, 6))]}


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
