# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0064cff0 (coll_cell_clear_rec) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python coll_cell_clear_rec.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_0064cff0

FUN_0064cff0 takes ECX a room record, EDX a rect {x0, y0, x1, y1} (+0 x0,
+4 y0, +8 x1, +0xc y1, the layout collision.md reads from FUN_0064cd70) and
a stack bits word, and returns with RET 4. It is the clear twin of the box
setter FUN_0064d060 (collision.md "The stamp family"): it resolves the room
holding the rect with the point lookup FUN_00463740(room, x0, y0), takes the
room's collision grid with room_collision_grid_get FUN_0061a010 (+0x20),
splits the rect across rooms with the piece splitter FUN_0064cdf0 (a piece
count; 0 for an empty rect or no grid), clears the first piece with
FUN_0064cce0 (piece, grid, bits) and, for a count over 1, calls itself once
per further piece (ECX the resolved room, EDX the piece, stack the bits).
Callers: FUN_0064dc00, FUN_0064dbc0 and itself.

The oracle hooks the point lookup (it answers the fake room block for a
record whose stack dword is non-zero, 0 for a zero one), the piece splitter
(it answers the case's counts and writes 0x10-byte pieces the recursion feeds
back) and the piece clear (it logs its arguments relative to the current
piece buffer); the grid getter runs for real on the fake room block. It
compares the lookup log, the piece log and the clear log. The return value is
whatever the last call left: the function sets none.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_ECX, UC_X86_REG_EDX,
                               UC_X86_REG_EDI, UC_X86_REG_ESI)

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x64cff0               # coll_cell_clear_rec itself
POINT_LOOKUP = 0x463740       # FUN_00463740(room, x, y), a stdcall with RET 4 (collision.md)
GRID_GET = 0x61a010           # room_collision_grid_get: returns [ECX+0x20], runs for real
PIECE_SPLIT = 0x64cdf0        # the piece splitter, a stdcall with RET 4
PIECE_CLEAR = 0x64cce0        # the piece clear, a stdcall with RET 4
PIECE_STRIDE = 0x10           # the pieces the splitter writes, this many bytes apart
OBJ_BLOCK = 0x60              # covers +0x20, the grid field
GRID_BLOCK = 0x40             # a sentinel the grid getter answers with
RECORD_BLOCK = 0x20
LIMIT = 2000


class Rig:
    """The lookup, splitter and clear hooks and their logs, installed once per
    emulator."""

    def __init__(self, machine):
        self.case = None
        self.lookup_log = []
        self.piece_log = []   # [the input record, the count answered]; deeper levels
        self.clear_log = []   # carry the record's offset from the piece buffer
        self.bases = []       # the splitter's piece buffers, one per level
        machine.hook(POINT_LOOKUP, self.on_lookup, 1)
        machine.hook(PIECE_SPLIT, self.on_piece, 1)
        machine.hook(PIECE_CLEAR, self.on_clear, 1)

    def reset(self, case):
        """Point the hooks at this case and clear the three logs."""
        self.case = case
        self.lookup_log = []
        self.piece_log = []
        self.clear_log = []
        self.bases = []

    def on_lookup(self, e):
        self.lookup_log.append([
            e.mu.reg_read(UC_X86_REG_ECX), e.mu.reg_read(UC_X86_REG_EDX), e.arg(0),
        ])
        return 0 if e.arg(0) == 0 else self.case["obj"]

    def on_piece(self, e):
        rec = e.mu.reg_read(UC_X86_REG_EDI)
        base = e.mu.reg_read(UC_X86_REG_ESI)
        count = e.r32(rec + 8)
        for j in range(count):
            piece = base + j * PIECE_STRIDE
            e.w32(piece + 0, 0x100 + j)
            e.w32(piece + 4, 0x200 + j)
            e.w32(piece + 8, self.case["next"])
            e.w32(piece + 0xC, 0x300 + j)
        # the root level logs the record's address; deeper ones its offset from
        # the piece buffer that holds it (the parent's, one level up the stack)
        origin = 0
        for b in self.bases:
            if b <= rec < b + 3 * PIECE_STRIDE:
                origin = b
                break
        self.piece_log.append([rec if not self.bases else rec - origin, count])
        self.bases.append(base)
        return count

    def on_clear(self, e):
        self.clear_log.append([
            e.mu.reg_read(UC_X86_REG_ECX) - self.bases[-1],
            e.mu.reg_read(UC_X86_REG_EAX),
            e.arg(0),
        ])
        return 1


def build_case(machine, case):
    """Write the rect and the fake room/grid blocks."""
    case["record"] = machine.alloc(RECORD_BLOCK)
    machine.w32(case["record"] + 0, case["rect0"])
    machine.w32(case["record"] + 4, case["rect4"])
    machine.w32(case["record"] + 8, case["count0"])
    machine.w32(case["record"] + 0xC, 0x300)
    case["obj"] = machine.alloc(OBJ_BLOCK)
    case["grid"] = machine.alloc(GRID_BLOCK)
    machine.w32(case["obj"] + 0x20, 0 if case["grid_zero"] else case["grid"])


def predict(case, bend=None):
    """The expected (lookup log, piece log, clear log), from the inputs only.

    ``bend`` distorts the model; each bend must diverge somewhere.
    """
    lookup_log = [[case["room_in"], case["rect0"], case["rect4"]]]
    piece_log = []
    clear_log = []
    if case["rect4"] == 0 and bend != "lookup_zero_ignored":
        return lookup_log, piece_log, clear_log          # the lookup found no room
    grid = 0 if case["grid_zero"] else case["grid"]
    if grid == 0 and bend != "grid_zero_ignored":
        return lookup_log, piece_log, clear_log          # the room has no grid
    piece_log.append([case["record"], case["count0"]])
    if case["count0"] <= 0 or (case["count0"] == 1 and bend == "count_stop_at_one"):
        return lookup_log, piece_log, clear_log          # no pieces to clear
    clear_log.append([
        PIECE_STRIDE if bend == "clear_record_offset" else 0,
        0 if bend == "grid_not_passed" else grid,
        0 if bend == "mask_dropped" else case["a1"],
    ])
    if case["count0"] > 1:
        kids = case["count0"] if bend == "recursion_count" else case["count0"] - 1
        child_count = case["count0"] if bend == "next_count_ignored" else case["next"]
        for i in range(kids):
            if bend == "recursion_start_record":
                lookup_log.append([case["obj"], 0x100, 0x200])
            else:
                lookup_log.append([case["obj"], 0x100 + i + 1, 0x200 + i + 1])
            piece_log.append([PIECE_STRIDE * (i + 1), child_count])
            if child_count > 0:
                clear_log.append([0, case["grid"], case["a1"]])
    return lookup_log, piece_log, clear_log


MUTATIONS = {
    "lookup_zero_ignored": "the model clears pieces although the lookup found no room",
    "grid_zero_ignored": "the model clears pieces although the room has no grid",
    "clear_record_offset": "the clear gets the second piece instead of the first",
    "recursion_count": "the model recurses the piece count times instead of the count minus one",
    "recursion_start_record": "the recursion re-passes the first piece instead of each further one",
    "mask_dropped": "the clear gets 0 bits instead of the stack word",
    "grid_not_passed": "the clear gets 0 instead of the room's grid",
    "count_stop_at_one": "a single piece stops the function instead of being cleared",
    "next_count_ignored": "the pieces carry the root count instead of the model's next count",
}


def make_case(rng):
    return {
        "room_in": rng.randrange(0x40000000, 0x50000000) | 1,
        "rect0": rng.randrange(0, 0x100),
        "rect4": rng.choice([0, rng.randrange(1, 0x100)]),
        "count0": rng.randrange(0, 4),
        "next": rng.randrange(0, 2),
        "grid_zero": rng.random() < 0.2,
        "a1": rng.choice([0, rng.randrange(1, 0x10000)]),
    }


FIXED_CASES = [
    # the lookup finds no room (rect +4 is 0): nothing runs
    {"room_in": 0x41410000, "rect0": 0x11, "rect4": 0, "count0": 2, "next": 1, "grid_zero": False, "a1": 0x40},
    # the room has no grid: the lookup runs, nothing else
    {"room_in": 0x41410001, "rect0": 0x12, "rect4": 0x20, "count0": 2, "next": 1, "grid_zero": True, "a1": 0x1000},
    # the splitter answers 0 pieces: nothing is cleared
    {"room_in": 0x41410002, "rect0": 0x13, "rect4": 0x21, "count0": 0, "next": 0, "grid_zero": False, "a1": 0x100},
    # a single piece is cleared, no recursion
    {"room_in": 0x41410003, "rect0": 0x14, "rect4": 0x22, "count0": 1, "next": 0, "grid_zero": False, "a1": 0x400},
    # two pieces: one child, which finds 0 pieces of its own
    {"room_in": 0x41410004, "rect0": 0x15, "rect4": 0x23, "count0": 2, "next": 0, "grid_zero": False, "a1": 0x10},
    # three pieces with children that clear one piece each
    {"room_in": 0x41410005, "rect0": 0x16, "rect4": 0x24, "count0": 3, "next": 1, "grid_zero": False, "a1": 0x2000},
]


def observe(case, rig):
    """What the run left: the three logs."""
    return {
        "lookup_log": rig.lookup_log,
        "piece_log": rig.piece_log,
        "clear_log": rig.clear_log,
    }


def first_diff(want, got):
    for key in want:
        if want[key] != got[key]:
            return f"{key}: the model says {want[key]!r}, the function gives {got[key]!r}"
    return None


def check_case(machine, rig, case):
    build_case(machine, case)
    rig.reset(case)
    machine.call(FUNC, case["a1"], ecx=case["room_in"], edx=case["record"],
                 limit=LIMIT, require_return=True)
    got = observe(case, rig)
    want = dict(zip(("lookup_log", "piece_log", "clear_log"), predict(case)))
    diff = first_diff(want, got)
    if diff is not None:
        raise SystemExit(f"case {case}: {diff}")


def mutated_check(machine, rig, name, case):
    """One bent-expectation run against the real function; None when it matches."""
    build_case(machine, case)
    rig.reset(case)
    machine.call(FUNC, case["a1"], ecx=case["room_in"], edx=case["record"],
                 limit=LIMIT, require_return=True)
    got = observe(case, rig)
    want = dict(zip(("lookup_log", "piece_log", "clear_log"), predict(case, bend=name)))
    diff = first_diff(want, got)
    if diff is not None:
        return diff
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=60)
    parser.add_argument("--seed", type=int, default=20261215)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe
    if exe is None:
        env_var = os.environ.get("D2_GAME_EXE")
        exe = Path(env_var) if env_var else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    rig = Rig(machine)
    rng = random.Random(args.seed)
    cases = list(FIXED_CASES)
    while len(cases) < args.count:
        cases.append(make_case(rng))

    for index, case in enumerate(cases):
        try:
            check_case(machine, rig, case)
        except SystemExit as stop:
            raise SystemExit(f"case {index}: {stop}") from None
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} coll_cell_clear_rec")

    if not args.mutation_check:
        return

    uncaught = []
    for name, reason in MUTATIONS.items():
        caught_at = None
        for index, case in enumerate(FIXED_CASES):
            problem = mutated_check(machine, rig, name, case)
            if problem is not None:
                caught_at = f"fixed case {index} ({reason}): {problem}"
                break
        if caught_at is None:
            uncaught.append(name)
            print(f"NOT caught {name}: {reason}")
        else:
            print(f"caught {name}: {caught_at}")

    if uncaught:
        raise SystemExit("mutations not caught: " + ", ".join(uncaught))


if __name__ == "__main__":
    main()