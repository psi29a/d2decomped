# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0064d060 (grid_set_rect_bits) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python grid_set_rect_bits.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_0064d060

FUN_0064d060 (0x0064d060..0x0064d0cf, 112 bytes) stamps a rectangle's bits
on room collision grids. Fastcall with the room in ECX and the rect
{x0, y0, x1, y1} in EDX, plus the bits (ret 4). It finds the room holding
the rect with FUN_00463740(room, x0, y0) and returns when that room or its
grid FUN_0061a010(room) is null. FUN_0064cdf0 splits the rect into pieces
of 0x10 bytes written at a local buffer and answers the piece count. When
the count is positive, FUN_0064cd70(piece 0, bits) with the grid in EAX
ORs the bits into the first piece, and for a count over 1 the function
calls itself once for each further piece, with the found room in ECX.
The callees are stubbed and recorded; the recursion runs game.exe's code.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
LIMIT = 20000
SEED = 672
NAME = "grid_set_rect_bits"

FUNC = 0x0064D060
ROOM_AT = 0x00463740
GRID_GET = 0x0061A010
SPLIT = 0x0064CDF0
SET_BITS = 0x0064CD70

RIG = None


class Rig:
    def __init__(self, machine):
        self.case = None
        self.room = 0
        self.start = 0
        self.found = 0
        self.grid = 0
        self.calls = []
        machine.hook(ROOM_AT, self._room, 1)
        machine.hook(GRID_GET, self._grid, 0)
        machine.hook(SPLIT, self._split, 1)
        machine.hook(SET_BITS, self._set, 1)

    def _room(self, e):
        ecx = e.mu.reg_read(emu.UC_X86_REG_ECX)
        self.calls.append(("room", "start" if ecx == self.start else "found" if ecx == self.found else "other",
                           e.mu.reg_read(emu.UC_X86_REG_EDX), e.arg(0)))
        self.room = self.found if self.case["found"] else 0
        return self.room

    def _grid(self, e):
        self.calls.append(("grid", e.mu.reg_read(emu.UC_X86_REG_ECX) == self.found))
        return self.grid if self.case["grid"] else 0

    def _split(self, e):
        rect = e.mu.reg_read(emu.UC_X86_REG_EDI)
        out = e.mu.reg_read(emu.UC_X86_REG_ESI)
        key = tuple(e.r32(rect + 4 * i) for i in range(4))
        pieces = self.case["pieces"].get(",".join(str(v) for v in key), [])
        self.calls.append(("split", e.arg(0) == self.found, key))
        for i, piece in enumerate(pieces):
            for j, v in enumerate(piece):
                e.w32(out + 0x10 * i + 4 * j, v)
        return len(pieces)

    def _set(self, e):
        piece = e.mu.reg_read(emu.UC_X86_REG_ECX)
        self.calls.append(("set", e.mu.reg_read(emu.UC_X86_REG_EAX) == self.grid,
                           tuple(e.r32(piece + 4 * i) for i in range(4)), e.arg(0)))
        return 0


def setup(machine):
    global RIG
    RIG = Rig(machine)


def run_case(machine, case):
    rig = RIG
    rig.case = case
    rig.calls = []
    rig.room = machine.alloc(0x40)
    rig.start = rig.room
    rig.found = machine.alloc(0x40)
    rig.grid = machine.alloc(0x40)
    rect = machine.alloc(0x10)
    for i, v in enumerate(case["rect"]):
        machine.w32(rect + 4 * i, v)
    machine.call(FUNC, case["bits"], ecx=rig.room, edx=rect, limit=LIMIT, require_return=True)
    return rig.calls


def key_of(rect):
    return ",".join(str(v) for v in rect)


def model(case, bits_override=None):
    calls = []
    bits = case["bits"] if bits_override is None else bits_override

    def visit(room_is_start, rect):
        calls.append(("room", "start" if room_is_start else "found", rect[0], rect[1]))
        if not case["found"]:
            return
        calls.append(("grid", True))
        if not case["grid"]:
            return
        pieces = case["pieces"].get(key_of(rect), [])
        calls.append(("split", True, tuple(rect)))
        if not pieces:
            return
        calls.append(("set", True, tuple(pieces[0]), bits))
        for piece in pieces[1:]:
            visit(False, piece)

    visit(True, case["rect"])
    return calls


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "bits_plus_1":
        return model(case, bits_override=(case["bits"] + 1) & 0xFFFFFFFF)
    if name == "no_recursion":
        calls = model(case)
        # keep only the first visit: drop calls after the first set and its following recursion
        out = []
        seen_set = False
        for c in calls:
            if seen_set:
                break
            out.append(c)
            if c[0] == "set":
                seen_set = True
        return out
    if name == "y_from_x1":
        calls = model(case)
        return [("room", c[1], c[2], case["rect"][2]) if c[0] == "room" and c[1] == "start" else c for c in calls]
    if name == "found_room_not_used":
        calls = model(case)
        return [("room", "start", c[2], c[3]) if c[0] == "room" else c for c in calls]
    raise ValueError(name)


MUTATIONS = {
    "bits_plus_1": "bits argument incremented",
    "no_recursion": "further pieces not stamped",
    "y_from_x1": "room lookup uses rect x1 as y",
    "found_room_not_used": "recursion restarts from the original room",
}

FIXED_CASES = [
    {"found": 1, "grid": 1, "rect": [1, 2, 3, 4], "bits": 5, "pieces": {"1,2,3,4": [[1, 2, 3, 4]]}},
    {"found": 0, "grid": 1, "rect": [1, 2, 3, 4], "bits": 5, "pieces": {"1,2,3,4": [[1, 2, 3, 4]]}},
    {"found": 1, "grid": 0, "rect": [1, 2, 3, 4], "bits": 5, "pieces": {"1,2,3,4": [[1, 2, 3, 4]]}},
    {"found": 1, "grid": 1, "rect": [1, 2, 3, 4], "bits": 5, "pieces": {}},
    {"found": 1, "grid": 1, "rect": [1, 2, 9, 4], "bits": 7,
     "pieces": {"1,2,9,4": [[1, 2, 5, 4], [6, 2, 9, 4]], "6,2,9,4": [[6, 2, 9, 4]]}},
    {"found": 1, "grid": 1, "rect": [1, 2, 9, 8], "bits": 7,
     "pieces": {"1,2,9,8": [[1, 2, 5, 4], [6, 2, 9, 4], [1, 5, 5, 8]],
                "6,2,9,4": [[6, 2, 9, 4]], "1,5,5,8": [[1, 5, 5, 8]]}},
]


def make_case(rng):
    case = rng.choice(FIXED_CASES)
    dx, dy = rng.randrange(0, 1000), rng.randrange(0, 1000)

    def shift(rect):
        return [rect[0] + dx, rect[1] + dy, rect[2] + dx, rect[3] + dy]

    pieces = {}
    for key, values in case["pieces"].items():
        original = [int(v) for v in key.split(",")]
        pieces[key_of(shift(original))] = [shift(v) for v in values]
    return {"found": case["found"], "grid": case["grid"], "rect": shift(case["rect"]),
            "bits": rng.choice([0, 1, 5, 7, 0xFFFF, 0xFFFFFFFF, rng.randrange(1 << 32)]),
            "pieces": pieces}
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
