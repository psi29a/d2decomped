# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0066c9c0 (wall_area_records) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python wall_area_records.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_0066c9c0

FUN_0066c9c0 (0x0066c9c0..0x0066ca49, 138 bytes) fills the area field
(+0x10) of every wall tile of a room, one stack argument the room, ret 4.
The tiles are the array at [[room+0x54]+0x14], count at +4, stride 0x30.
For each tile, when the room's logicals (room +0x64) are null or their
first byte has bit 0 set, the field is 0. Otherwise it is
FUN_0067c570(ECX logicals +0x1c, EDX tile +8, stack tile +0xc). The room
offsets +0x34 and +0x38 are added and subtracted again, so the tile's own
offsets are passed. FUN_0067c570 is stubbed and recorded.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
LIMIT = 20000
SEED = 721
NAME = "wall_area_records"

FUNC = 0x0066C9C0
AREA_AT = 0x0067C570


class Rig:
    def __init__(self, machine):
        self.machine = machine
        self.case = None
        self.calls = []
        self.room = machine.alloc(0x80)
        self.block = machine.alloc(0x40)
        self.tiles = machine.alloc(0x30 * 6)
        self.logicals = machine.alloc(0x40)
        machine.w32(self.room + 0x54, self.block)
        machine.w32(self.block + 0x14, self.tiles)
        machine.hook(AREA_AT, self._area, 1)

    def reset(self, case):
        self.case = case
        self.calls = []

    def _area(self, e):
        x = e.mu.reg_read(UC_X86_REG_EDX)
        y = e.arg(0)
        self.calls.append((e.mu.reg_read(UC_X86_REG_ECX) - self.logicals, x, y))
        return (x * 7 + y * 3 + 1) & 0xFFFFFFFF


RIG = None


def setup(machine):
    global RIG
    RIG = Rig(machine)


def run_case(machine, case):
    rig = RIG
    rig.reset(case)
    m = machine
    m.w32(rig.block + 0x18, len(case["tiles"]))
    m.w32(rig.room + 0x34, case["ox"])
    m.w32(rig.room + 0x38, case["oy"])
    m.w32(rig.room + 0x64, rig.logicals if case["logicals"] else 0)
    m.mu.mem_write(rig.logicals, bytes([case["lflag"]]))
    for i, (x, y) in enumerate(case["tiles"]):
        m.w32(rig.tiles + i * 0x30 + 8, x)
        m.w32(rig.tiles + i * 0x30 + 0xC, y)
        m.w32(rig.tiles + i * 0x30 + 0x10, 0xEEEEEEEE)
    m.call(FUNC, rig.room, limit=LIMIT, require_return=True)
    fields = [m.r32(rig.tiles + i * 0x30 + 0x10) for i in range(len(case["tiles"]))]
    return fields, list(rig.calls)


def model(case, bit=1, offset=0x1C, keep_offsets=False):
    calls = []
    fields = []
    for x, y in case["tiles"]:
        if not case["logicals"] or case["lflag"] & bit:
            fields.append(0)
            continue
        if keep_offsets:
            x = (x + case["ox"]) & 0xFFFFFFFF
            y = (y + case["oy"]) & 0xFFFFFFFF
        calls.append((offset, x, y))
        fields.append((x * 7 + y * 3 + 1) & 0xFFFFFFFF)
    return fields, calls


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "bit_1_tested":
        return model(case, bit=2)
    if name == "logicals_base":
        return model(case, offset=0)
    if name == "room_offsets_kept":
        return model(case, keep_offsets=True)
    if name == "flag_ignored":
        return model(dict(case, lflag=0))
    raise ValueError(name)


MUTATIONS = {
    "bit_1_tested": "logicals bit 1 tested instead of bit 0",
    "logicals_base": "FUN_0067c570 given logicals instead of logicals +0x1c",
    "room_offsets_kept": "room offsets left in the coordinates",
    "flag_ignored": "logicals flag bit 0 ignored",
}

FIXED_CASES = [
    {"tiles": [(1, 2), (3, 4)], "ox": 10, "oy": 20, "logicals": True, "lflag": 0},
    {"tiles": [(1, 2), (3, 4)], "ox": 10, "oy": 20, "logicals": True, "lflag": 1},
    {"tiles": [(1, 2)], "ox": 10, "oy": 20, "logicals": True, "lflag": 2},
    {"tiles": [(5, 6)], "ox": 0, "oy": 0, "logicals": False, "lflag": 0},
    {"tiles": [], "ox": 1, "oy": 1, "logicals": True, "lflag": 0},
    {"tiles": [(0xFFFFFFFF, 7), (8, 9), (10, 11)], "ox": 3, "oy": 4, "logicals": True, "lflag": 4},
]


def make_case(rng):
    n = rng.randrange(0, 6)
    return {"tiles": [(rng.randrange(1 << 32), rng.randrange(1 << 32)) for _ in range(n)],
            "ox": rng.randrange(1 << 16), "oy": rng.randrange(1 << 16), "logicals": rng.random() < 0.8,
            "lflag": rng.choice([0, 1, 2, 3])}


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
