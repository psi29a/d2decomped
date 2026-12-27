# SPDX-License-Identifier: GPL-3.0-or-later
r"""Check the outdoor road pass FUN_00680b10 in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python outdoor_road_floor.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00680b10

FUN_00680b10 (`0x680b10..0x680c74`, one stack word and `ret 4`) is the second half of drlg.md's road
step: the roads are already drawn into a mask grid, and this turns every set cell of that mask into a
floor tile.

    00680b16  mov eax,[ebp+8] / mov edx,[eax+0x3c]      ; the record's +0x3c count (y) and its +0x40
             mov ecx,[eax+0x20]                          ; count (x); +0x20 points at a grid block
    00680b25  add edx,ebx / cmp edx,1 / jl done         ; a do-while guard: nothing runs unless y >= 0
    00680b34  lea edi,[ecx+0x3c]                         ; the mask grid object sits at +0x3c of it
    00680b37  mov eax,[eax+0x40] / add eax,1             ; the index starts one above the x count
    00680b44  call 0x6809c0                              ; nine cell reads around it (frontier-ring.md)
    00680b4c  cmp ecx,1 / jl next_row                    ; and every index from there down to 1
    00680b60  cmp [ebp-0x1c],0 / je next                 ; the centre cell has to be set
    00680b6a..00680bc3   its eight neighbours become a mask, the centre left out: bit 7 (x-1,y+1),
                         bit 6 (x,y+1), bit 5 (x+1,y+1), bit 4 (x-1,y), bit 3 (x+1,y), bit 2 (x-1,y-1),
                         bit 1 (x,y-1), bit 0 (x+1,y-1)
    00680bc7  mov al,[0x6f2700 + mask]                   ; the 256-byte style table
    00680be0..00680beb   and a nonzero byte writes 0x82 | byte << 8 into the floor grid's cell
                         (row offset x-1, column y-1) through FUN_0067c4f0 with kind 3
    00680bf3..00680c45   then the nine reads slide one index down (out[1] = out[2], out[3] = out[4],
                         out[0] = out[1], out[6] = out[7], out[7] = out[8], out[4] = out[5]) and only
                         three cells are re-read, which is the array the next index would build
    00680c60  add ebx,1 / cmp ebx,[y+1] / jle           ; every y count up to it, so x runs w+1..1

Two things are worth writing down. The style table answers 0 for exactly the sixteen masks whose set
bits all fall in {0, 2, 5, 7} — the four far corners — so a set mask cell with no edge-sharing filled
neighbour keeps whatever floor it already had; and the sliding window means an index one below the
previous one reuses six of its nine reads.

## The oracle

The record's +0x20 points at a planted block whose +0x28 holds the floor grid object and whose +0x3c
holds the mask grid object, each of them {a cell array, an array of row offsets}; the mask is planted
with random set cells. game.exe runs its own code for all of it — FUN_006809c0's nine reads and
FUN_0067c570's cell arithmetic are left alone — and only FUN_0067c4f0, which reaches the setter table
at 0x749bac, is hooked: it records what it was handed and stores the word where game.exe would. The
model derives the same cells in the same order, then reads every floor cell back to check that the
words landed where they should and nowhere else.

`--mutation-check` bends the model one defect at a time and requires each to fail; the fixed cases go
first so `--count 1` reaches them.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x680B10
STOCK = bytes.fromhex("558bec")        # push ebp; mov ebp,esp
assert len(STOCK) == 3, f"STOCK is {len(STOCK)} bytes"

RECORD_ROWS = 0x3C             # the record's y count: y runs 1 .. it + 1
RECORD_COLS = 0x40             # its x count: indices run it + 1 down to 1
RECORD_BLOCK = 0x20            # a pointer to the grid block
FLOOR_OBJECT = 0x28            # the floor grid object inside that block (drlg.md)
MASK_OBJECT = 0x3C             # and the mask grid this function reads from
GRID_CELLS = 0x0               # a grid object: its cell array ...
GRID_ROW_OFFSETS = 0x4         # ... and the offset of each of its rows
SETTER_CALL = 0x67C4F0         # the cell write: three words, ret 0xc
STYLE_TABLE = 0x6F2700         # the 256-byte table the eight neighbour bits index
SETTER_KIND = 3                # the word pushed at 0x680bd5: kind 3 picks a store-the-word setter
                               # out of the table at 0x749bac
SEQ_SHIFT = 8                  # the tile word is 0x82 | style << 8 (0x680be0)
FLOOR_MARKER = 0xDEADBEEF      # what an untouched floor cell keeps, so a write shows
ROW_PADDING = 2                # rows and columns the grids get beyond the counts
COLUMN_PADDING = 2
CALL_LIMIT = 8_000_000


class CaseFailure(Exception):
    pass


def signed(value):
    """A dword as `cmp`/`jl`, `cmp`/`jge` and `cmp`/`jle` see it."""
    return value - (1 << 32) if value >> 31 else value


class Machine(emu.Emu):
    """The emulator with the addresses these hooks and the model read."""

    def __init__(self, path):
        super().__init__(path)
        self.record = 0
        self.floor_object = 0      # the floor grid object inside the block, at +0x28
        self.cells = {}            # a floor cell's address to its (row, column)


def grid_of(machine, block, offset, row_count, column_count):
    """One planted grid object: `row_count` rows of `column_count` cells, and its addresses."""
    cells = machine.alloc(row_count * column_count * 4)
    rows = machine.alloc(row_count * 4)
    for row in range(row_count):
        machine.w32(rows + 4 * row, row * column_count)
    machine.w32(block + offset, cells)
    machine.w32(block + offset + GRID_ROW_OFFSETS, rows)
    return cells, rows


def plant(machine, case):
    """The record and its two grids: the mask planted with cells, the floor with a marker."""
    row_count = max(case["x"] + 3, 4) + ROW_PADDING
    column_count = max(case["y"] + 3, 6) + COLUMN_PADDING
    block = machine.alloc(0x48)
    floor_cells, floor_rows = grid_of(machine, block, FLOOR_OBJECT, row_count, column_count)
    mask_cells, mask_rows = grid_of(machine, block, MASK_OBJECT, row_count, column_count)
    cells = case["cells"]
    for row in range(row_count):
        for column in range(column_count):
            value = 1 if (row < len(cells) and column < len(cells[row]) and cells[row][column]) else 0
            machine.w32(mask_cells + 4 * (row * column_count + column), value)
    machine.cells = {}
    for row in range(row_count):
        machine.w32(floor_rows + 4 * row, row * column_count)
        for column in range(column_count):
            address = floor_cells + 4 * (row * column_count + column)
            machine.w32(address, FLOOR_MARKER)
            machine.cells[address] = (row, column)

    record = machine.alloc(0x48)
    machine.w32(record + RECORD_BLOCK, block)
    machine.w32(record + RECORD_ROWS, case["y"])
    machine.w32(record + RECORD_COLS, case["x"])
    machine.record = record
    machine.floor_object = block + FLOOR_OBJECT


class World:
    """The cell write this function makes, recorded and carried out where game.exe would put it."""

    def __init__(self, machine):
        self.machine = machine
        self.log = []
        head = bytes(machine.read(FUNC, len(STOCK)))
        if head != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} does not carry the {len(STOCK)} head bytes "
                             f"the oracle reads")
        machine.hook(SETTER_CALL, self._set_cell, 3)

    def _set_cell(self, event):
        """FUN_0067c4f0: a row offset, a column in EDX and a word, stored the way its setter does."""
        machine = self.machine
        grid = event.mu.reg_read(UC_X86_REG_ECX)
        row = event.arg(0)
        column = event.mu.reg_read(UC_X86_REG_EDX)
        word = event.arg(1)
        kind = event.arg(2)
        if grid != machine.floor_object:
            self.log.append(("grid", grid))               # not the floor grid: nothing to store
            return 0
        cells = machine.r32(grid + GRID_CELLS)
        rows = machine.r32(grid + GRID_ROW_OFFSETS)
        offset = machine.r32(rows + 4 * row)
        machine.w32(cells + 4 * (offset + column), word)
        self.log.append(("set", row, column, word & 0xFFFFFFFF, kind))
        return 0


def claim_on(case, name):
    """Whether this run plants that defect in the model."""
    return case.get("claim") == name


def mask_cell(machine, block, index, count):
    """One mask cell: its row is the grid's row-offset array at `index`, its column `count`."""
    base = machine.r32(block + MASK_OBJECT)
    rows = machine.r32(block + MASK_OBJECT + GRID_ROW_OFFSETS)
    return machine.r32(base + 4 * (machine.r32(rows + 4 * index) + count))


def neighbour_mask(machine, block, index, count, case):
    """The nine reads around one mask cell and the eight-bit mask they leave (0x680b6a..0x680bc3).

    The reads go out by grid row first, so `index` picks the row offset and `count` the column.
    """
    east = index + 1
    west = index - 1
    below = count - 1
    above = count + 1
    around = [mask_cell(machine, block, east, below), mask_cell(machine, block, index, below),
              mask_cell(machine, block, west, below),
              mask_cell(machine, block, east, count), mask_cell(machine, block, index, count),
              mask_cell(machine, block, west, count),
              mask_cell(machine, block, east, above), mask_cell(machine, block, index, above),
              mask_cell(machine, block, west, above)]
    if claim_on(case, "centre_in_the_mask"):
        around[3] = 1 if around[4] else 0
    mask = 0
    for value in (around[8], around[7], around[6], around[5], around[3], around[2], around[1],
                  around[0]):
        mask = ((mask << 1) | (1 if value else 0)) & 0xFF
    if claim_on(case, "mask_bits_reversed"):
        mask = sum(((mask >> bit) & 1) << (7 - bit) for bit in range(8))
    return around, mask


def expected(machine, case):
    """The writes one case should make, in the order game.exe makes them."""
    log = []
    record = machine.record
    y_count = signed(machine.r32(record + RECORD_ROWS))
    x_count = signed(machine.r32(record + RECORD_COLS))
    block = machine.r32(record + RECORD_BLOCK)
    if y_count + 1 < 1 and not claim_on(case, "negative_row_guard_dropped"):
        return log
    end = y_count if claim_on(case, "outer_count_off_by_one") else y_count + 1
    count = 1
    while True:
        index = x_count + (0 if claim_on(case, "inner_count_off_by_one") else 1)
        while signed(index) >= 1:
            stop_above_one = claim_on(case, "inner_stops_above_one") and signed(index) <= 1
            if not stop_above_one:
                around, mask = neighbour_mask(machine, block, index, count, case)
                gate = bool(around[4])
                if claim_on(case, "gate_never_checked"):
                    gate = True
                elif claim_on(case, "gate_on_a_corner"):
                    gate = bool(around[0])
                if gate:
                    style = machine.r32(STYLE_TABLE + mask) & 0xFF
                    word = 0x82 | (style << SEQ_SHIFT)
                    if claim_on(case, "style_word_without_the_sequence"):
                        word = 0x82
                    elif claim_on(case, "sequence_in_the_low_byte"):
                        word = (0x82 << 8) | style
                    if style or claim_on(case, "zero_style_writes_anyway"):
                        row, column = index - 1, count - 1
                        if claim_on(case, "cell_row_and_column_swapped"):
                            row, column = column, row
                        elif claim_on(case, "window_offset_kept"):
                            row, column = index, count
                        log.append(("set", row & 0xFFFFFFFF, column & 0xFFFFFFFF, word,
                                    SETTER_KIND))
            index -= 1
        count += 1
        if count > end:
            break
    return log


def read_back(machine, case):
    """Every floor cell after the run, as (row, column, value) by address."""
    written = {(row, column): word for _, row, column, word, _ in case["writes"]}
    asked = []
    for address in sorted(machine.cells):
        row, column = machine.cells[address]
        asked.append((row, column, written.get((row, column), FLOOR_MARKER)))
    got = [(machine.cells[address][0], machine.cells[address][1], machine.r32(address))
           for address in sorted(machine.cells)]
    return got, asked


def verify(machine, world, case, claim=None):
    """Run the pass and diff its writes against the model, then read the floor back."""
    planted = dict(case)
    planted["claim"] = claim
    plant(machine, planted)
    world.log.clear()
    want = expected(machine, planted)             # from the planted state, before the run
    machine.call(FUNC, machine.record, limit=CALL_LIMIT)
    if world.log != want:
        raise CaseFailure(diff(world.log, want))
    planted["writes"] = want
    got, asked = read_back(machine, planted)
    if got != asked:
        raise CaseFailure(diff(got, asked))
    return case


def diff(rows, want):
    """The first entry that disagrees, for the failure text."""
    for index in range(max(len(rows), len(want))):
        got = rows[index] if index < len(rows) else None
        asked = want[index] if index < len(want) else None
        if got != asked:
            return f"entry {index}: got {got} want {asked}"
    return "the run and the model differ past their last entry"


def make(machine, seed, **overrides):
    """A case: two counts and a planted mask over them."""
    rng = random.Random(seed)
    x = rng.randrange(0, 9)
    y = rng.randrange(0, 9)
    cells = [[1 if rng.random() < 0.45 else 0 for _ in range(y + 3)] for _ in range(x + 3)]
    case = {"seed": seed, "x": x, "y": y, "cells": cells, "claim": None}
    case.update(overrides)
    return case


def pattern(rows, columns, keep):
    """A mask over `rows` x `columns` of the cells `keep(row, column)` picks."""
    return [[1 if keep(row, column) else 0 for column in range(columns)] for row in range(rows)]


FIXED = (
    ("an_empty_mask", {"x": 4, "y": 3, "cells": pattern(7, 6, lambda row, column: False)}),
    ("every_cell_set", {"x": 4, "y": 3, "cells": pattern(7, 6, lambda row, column: True)}),
    ("a_single_cell", {"x": 4, "y": 3,
                       "cells": pattern(7, 6, lambda row, column: (row, column) == (2, 2))}),
    ("no_y_at_all", {"x": 3, "y": -1, "cells": pattern(6, 6, lambda row, column: True)}),
    ("no_x_at_all", {"x": -2, "y": 3, "cells": pattern(6, 6, lambda row, column: True)}),
    ("one_cell_either_count", {"x": 0, "y": 0, "cells": pattern(3, 3, lambda r, c: True)}),
    ("a_wide_mask", {"x": 8, "y": 8,
                     "cells": pattern(11, 11, lambda row, column: (row + column) % 2 == 0)}),
    ("the_corners_only", {"x": 4, "y": 4,
                          "cells": pattern(7, 7, lambda row, column: row % 3 == 2
                                           and column % 3 == 2)}),
)

CLAIMS = ("gate_never_checked", "gate_on_a_corner", "centre_in_the_mask", "mask_bits_reversed",
          "style_word_without_the_sequence", "sequence_in_the_low_byte",
          "zero_style_writes_anyway", "cell_row_and_column_swapped", "window_offset_kept",
          "outer_count_off_by_one", "inner_count_off_by_one", "inner_stops_above_one",
          "negative_row_guard_dropped")


def baseline(machine, world, case, label):
    """The model and the run agree before any defect is planted."""
    try:
        verify(machine, world, case)
    except CaseFailure as err:
        raise SystemExit(f"baseline probe failed ({label}): {err}") from None


def run_case(machine, world, case):
    """One case, with the seed in the failure text."""
    try:
        verify(machine, world, case)
    except CaseFailure as err:
        raise SystemExit(f"case failed (seed {case['seed']}): {err}") from None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=40)
    parser.add_argument("--seed", type=int, default=20261223)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe
    env_var = os.environ.get("D2_GAME_EXE")
    if exe is None:
        exe = Path(env_var) if env_var else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = Machine(str(exe))
    world = World(machine)

    fixed = []
    for index, (name, overrides) in enumerate(FIXED):
        case = make(machine, 640_000 + index * 57, **overrides)
        run_case(machine, world, case)
        fixed.append((name, case))
    made = len(fixed)

    seed = args.seed
    while made < args.count:
        case = make(machine, seed + made)
        run_case(machine, world, case)
        made += 1
    print(f"ok: {made} cases for FUN_{FUNC:08x} outdoor_road_floor ({len(fixed)} of them fixed)")

    if args.mutation_check:
        for claim in CLAIMS:
            caught, probe = False, 0
            while not caught and probe < 60:      # the fixed cases first, then random probes
                if probe < len(fixed):
                    case, label = fixed[probe][1], f"fixed {fixed[probe][0]}"
                else:
                    step = seed + 9_000 + probe
                    case = make(machine, step)
                    label = f"seed {step}"
                baseline(machine, world, case, label)
                try:
                    verify(machine, world, case, claim=claim)
                except CaseFailure:
                    caught = True
                probe += 1
            if not caught:
                raise SystemExit(f"mutant {claim} was not caught")
            print(f"caught FUN_{FUNC:08x}.{claim}")
        print("mutants ok")


if __name__ == "__main__":
    main()