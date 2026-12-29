# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's room tile subtile clear, FUN_0064c580.

Run: cd tools/emu; .venv/bin/python -u room_tile_subtile_flags_clear.py --exe ../../../deps/bin/game.exe --mutation-check

# gaps-runs: 0064c580

Read from the disassembly (0x64c580..0x64c640, RET 4) and from
collision.md ("The grid (FUN_0064c900)", which has subtile row r of a tile
taking flag (4 - r) * 5 + c because the DT1 stores its rows bottom-up): one
stack word, the room's grid record at [EBP+8], EAX the tile record and ECX,
EDX two clipped offsets. A null record or a record whose cells at +0x20 read
null returns the incoming EAX without writing. Otherwise tile_get_28_ptr
(FUN_00604ce0, names.tsv row 00604ce0) turns the tile record into its byte
array at +0x28, and the run clears that array's subtile bytes out of the u16
cells: N = min(row, 0) + 5 destination rows starting at word row max(row, 0)
* stride, stride the word at record +8, and run row k reads source byte
(tile + 0x28) + 5 * (min(row, 0) + 4) - col - 5 * k + j into cell word
stride * (max(row, 0) + k) + j, for j from max(col, 0) while j is below
col + 5. Each of those writes is a MOVZX/NOT/AND (0x64c613..0x64c61b): the
cell word keeps every bit its own content and the tile's byte does not set,
and loses exactly the bits the tile's byte sets. That AND-NOT is where this
differs from the sibling walk at 0x64c640, whose MOV/JMP twin at 0x64c6d3
stores the byte into the word outright (measured today, both disassemblies).

Both coordinates clamp at 0 with SETLE/AND (0x64c5ad..0x64c5cd for the row,
0x64c5c8..0x64c5dc for the column), a signed guard (CMP EDX,EDI / JGE at
0x64c5e9) stops the run when max(row, 0) is no longer below row + 5 -- which
needs row + 5 to wrap past 0x7fffffff -- and the compare that starts each
row's writes (CMP/JL at 0x64c60e) drops them altogether from col -5 down,
once col + 5 reads at or below max(col, 0). EAX at the RET: col + 5 after a
run whose rows wrote, max(col, 0) when no row writes and on the wrap guard,
the incoming tile record on either null path. EBX, ESI, EDI and EBP come back
as they went in, and RET 4 pops the one word the caller pushed. Its call site
is FUN_0064c860 at 0x64c8d1 (XrefsTo, measured today).

Fifteen planted defects are caught by --mutation-check:
the_cell_is_overwritten_rather_than_cleared, the_clear_becomes_an_or,
the_source_byte_is_not_inverted, the_trimmed_run_keeps_its_full_length,
the_source_walks_down_with_the_rows, the_row_start_drops_its_trim,
the_destination_starts_at_row_zero, the_column_is_not_taken_out_of_the_source,
the_stride_comes_from_the_height_field, the_column_run_starts_at_zero,
the_inner_loop_includes_its_end, the_row_guard_is_dropped,
the_null_record_check_is_dropped, the_null_cells_check_is_dropped and
eax_at_return_is_zero. The cells read back are the u16 words of a guarded
span around the run, filled with values whose bits sit both inside and outside
the tile's bytes, so an AND-NOT that becomes a store or an OR still shows.

Re-check with "$GHIDRA_INSTALL_DIR/support/analyzeHeadless" ... -postScript
Disasm 0x64c580 0x64c640 and XrefsTo 0x64c580.
"""

import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_EBP,
                               UC_X86_REG_EDI, UC_X86_REG_EIP, UC_X86_REG_ESI,
                               UC_X86_REG_ESP)

import emu

FUNC = 0x64C580
NAME = "room_tile_subtile_flags_clear"
GRID_WORD = 0x8                                  # the record's word row stride
CELLS_WORD = 0x20                                # the record's u16 cell array
REC_BLOCK = 0x28                                 # bytes the rig gives the record
TILE_BLOCK = 0x200                               # bytes around the tile record
TILE_AT = 0x80                                   # where the tile record sits in it
TILE_BYTE = 0x28                                 # what tile_get_28_ptr adds
PRE_WORDS = 8                                    # words of fill before the cells
BLOCK_WORDS = 700                                # words of cell array the rig maps
POST_WORDS = 16                                  # words of fill after the cells
SPAN_WORDS = PRE_WORDS + BLOCK_WORDS + POST_WORDS
PRE_FILL = 0xE5E5
CELL_FILL = 0xF0F0
POST_FILL = 0xD9D9
ENTRY_EBX = 0x12345678                           # registers the run restores
ENTRY_ESI = 0x9ABCDEF0
ENTRY_EDI = 0x51525354
ENTRY_EBP = 0x77777777
MASK = 0xFFFFFFFF
CALL_LIMIT = 20000                               # a run stores at most a few dozen words
FINAL_ESP = emu.STACK + emu.STACK_SIZE - 0x1000  # where RET 4 leaves the stack

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"

CLAIMS = (
    "the_cell_is_overwritten_rather_than_cleared",
    "the_clear_becomes_an_or",
    "the_source_byte_is_not_inverted",
    "the_trimmed_run_keeps_its_full_length",
    "the_source_walks_down_with_the_rows",
    "the_row_start_drops_its_trim",
    "the_destination_starts_at_row_zero",
    "the_column_is_not_taken_out_of_the_source",
    "the_stride_comes_from_the_height_field",
    "the_column_run_starts_at_zero",
    "the_inner_loop_includes_its_end",
    "the_row_guard_is_dropped",
    "the_null_record_check_is_dropped",
    "the_null_cells_check_is_dropped",
    "eax_at_return_is_zero",
)


class CaseFailure(Exception):
    pass


def s32(value):
    """A 32-bit value read as a signed integer, the way CMP/JGE read it."""
    value &= MASK
    return value - 0x100000000 if value >= 0x80000000 else value


class Case:
    """One call: a grid record, a tile record and two clipped offsets."""

    def __init__(self, machine, stride=5, row=0, col=0, presets=None,
                 grid=True, cells=True):
        self.stride = stride
        self.row = row                            # the signed offset ECX carries
        self.col = col                            # the signed offset EDX carries
        self.presets = dict(presets or {})
        self.rec = machine.alloc(REC_BLOCK) if grid else 0
        self.span = machine.alloc(SPAN_WORDS * 2)
        self.cells = self.span + PRE_WORDS * 2 if cells else 0
        self.tile_block = machine.alloc(TILE_BLOCK)
        self.tile = self.tile_block + TILE_AT
        self.fill = bytes((index * 13 + 5) & 0xFF for index in range(TILE_BLOCK))

    def source_byte(self, offset):
        """The byte game.exe reads at an offset from the tile record plus 0x28."""
        index = TILE_AT + TILE_BYTE + offset
        if not 0 <= index < TILE_BLOCK:
            raise CaseFailure(f"source offset {offset} leaves the tile block")
        return self.fill[index]

    def pre_value(self, index):
        """The word the rig writes at span index, before the call."""
        if index < PRE_WORDS:
            return PRE_FILL
        if index >= PRE_WORDS + BLOCK_WORDS:
            return POST_FILL
        return self.presets.get(index - PRE_WORDS, CELL_FILL)

    def pre_at(self, address):
        """The word written at an address before the call, or 0 off the span."""
        index = (address - self.span) // 2
        if 0 <= index < SPAN_WORDS:
            return self.pre_value(index)
        return 0

    def arm(self, machine):
        """Write the record, the tile's byte array and the guarded cell span."""
        if self.rec:
            grid = machine.view("grid", self.rec)
            grid.w = self.stride
            grid.h = self.stride + 3             # another word, for one mutant
            grid.cells = self.cells
        machine.mu.mem_write(self.tile_block, self.fill)
        for index in range(SPAN_WORDS):
            machine.mu.mem_write(self.span + index * 2,
                                 struct.pack("<H", self.pre_value(index)))


def simulate(case, claim=None):
    """What one call leaves: the cell words it changes and its EAX at the RET."""
    if case.rec == 0:
        if claim != "the_null_record_check_is_dropped":
            return {}, case.tile & MASK
        stride, cells = 0, 0                  # a null record's own words read as data
    elif case.cells == 0:
        if claim != "the_null_cells_check_is_dropped":
            return {}, case.tile & MASK
        stride, cells = case.stride, 0             # the null pointer read as an array
    else:
        stride = (case.stride + 3) if claim == "the_stride_comes_from_the_height_field" \
            else case.stride
        cells = case.cells

    row_in = case.row
    col_in = case.col
    row_end = (row_in + 5) & MASK
    end = (col_in + 5) & MASK
    start = max(row_in, 0)                       # what SETLE/AND leaves at 0x64c5c6
    first = max(col_in, 0)

    guard = s32(start) >= s32(row_end)
    if claim == "the_row_guard_is_dropped":
        guard = False
    if guard:
        return {}, first if claim != "eax_at_return_is_zero" else 0

    rows = row_end - start                        # min(row, 0) + 5 of them
    if claim == "the_trimmed_run_keeps_its_full_length":
        rows = 5
    trim = 4 if claim == "the_row_start_drops_its_trim" else min(row_in, 0) + 4
    column = first if claim == "the_column_is_not_taken_out_of_the_source" else col_in
    row_step = 0 if claim == "the_destination_starts_at_row_zero" else start
    step = 0 if claim == "the_source_walks_down_with_the_rows" else -5
    bound = end + 1 if claim == "the_inner_loop_includes_its_end" else end

    current = {}                                  # the cells as this call finds them
    for k in range(rows):
        row_word = (row_step + k) * stride
        column_index = 0 if claim == "the_column_run_starts_at_zero" else first
        while s32(column_index) < s32(bound):
            address = (cells + 2 * ((row_word + column_index) & MASK)) & MASK
            offset = 5 * trim - column + step * k + column_index
            byte = case.source_byte(offset) & 0xFF
            held = current.get(address, case.pre_at(address))   # AND-NOT reads the cell
            if claim == "the_cell_is_overwritten_rather_than_cleared":
                value = byte
            elif claim == "the_clear_becomes_an_or":
                value = (held | byte) & 0xFFFF
            elif claim == "the_source_byte_is_not_inverted":
                value = held & byte                     # the AND without its NOT
            else:
                value = (held & ~byte) & 0xFFFF   # the MOVZX/NOT/AND at 0x64c61b
            current[address] = value
            column_index += 1

    wrote = s32(first) < s32(end)               # whether any row's compare passes
    want_eax = end if wrote else first
    if claim == "eax_at_return_is_zero":
        want_eax = 0
    return current, want_eax


def verify(machine, case, claim=None):
    """One real call against the model, or against a bent one when claimed."""
    case.arm(machine)
    writes, want_eax = simulate(case, claim)
    machine.call(FUNC, case.rec, ecx=case.row & MASK, edx=case.col & MASK,
                 limit=CALL_LIMIT,
                 regs={"eax": case.tile, "ebx": ENTRY_EBX, "esi": ENTRY_ESI,
                       "edi": ENTRY_EDI, "ebp": ENTRY_EBP})
    mu = machine.mu
    diffs = []
    for index in range(SPAN_WORDS):
        address = case.span + index * 2
        want = writes.get(address, case.pre_value(index))
        got = machine.r16(address)
        if got != want:
            diffs.append(f"the word at span +{index} is {got:#x}, the model wants {want:#x}")
    got = mu.reg_read(UC_X86_REG_EAX)
    if got != want_eax:
        diffs.append(f"EAX is {got:#x}, the model wants {want_eax:#x}")
    for name, register, keep in (("EBX", UC_X86_REG_EBX, ENTRY_EBX),
                                 ("ESI", UC_X86_REG_ESI, ENTRY_ESI),
                                 ("EDI", UC_X86_REG_EDI, ENTRY_EDI)):
        got = mu.reg_read(register)
        if got != keep:
            diffs.append(f"{name} is {got:#x}, the caller put {keep:#x} in it")
    got = mu.reg_read(UC_X86_REG_EBP)
    if got != ENTRY_EBP:
        diffs.append(f"EBP is {got:#x}, the caller put {ENTRY_EBP:#x} in it")
    got = mu.reg_read(UC_X86_REG_ESP)
    if got != FINAL_ESP:
        diffs.append(f"ESP is {got:#x}, RET 4 leaves it at {FINAL_ESP:#x}")
    got = mu.reg_read(UC_X86_REG_EIP)
    if got != emu.RET_MAGIC:
        diffs.append(f"the run stopped at {got:#x}")
    if diffs:
        raise CaseFailure("; ".join(diffs[:6]))


def fixed_cases(machine):
    """The cases that pin each part of the reading."""
    return [
        Case(machine),                                              # a 5x5 clear at (0, 0)
        Case(machine, stride=6, row=2, col=3),                       # an inside run
        Case(machine, grid=False, row=1, col=1),                     # a null record
        Case(machine, cells=False, row=0, col=0),                    # null cells
        Case(machine, stride=5, row=-1, col=2,
             presets={6: 0xFFFF, 7: 0x00FF, 12: 0xBEEF}),            # a trimmed run over set bits
        Case(machine, stride=5, row=-4, col=0),                      # the trim to one row
        Case(machine, stride=5, row=1, col=-2),                      # a clipped column
        Case(machine, stride=5, row=1, col=-5),                      # no row writes at all
        Case(machine, stride=5, row=0, col=0,
             presets={index: 0xFF00 for index in range(8)}),         # only high bits set
        Case(machine, stride=4, row=0x7FFFFFFD, col=2),              # the wrap guard
        Case(machine, stride=4, row=0x7FFFFFFB, col=2),              # just below it
    ]


def random_cases(rng, machine, count):
    """Calls with other strides, offsets, presets and null records."""
    cases = []
    for _ in range(count):
        row = rng.choice([rng.randrange(0, 25), rng.randrange(0, 25),
                          -rng.randrange(1, 5), -5])
        col = rng.choice([rng.randrange(0, 25), rng.randrange(0, 25),
                          -rng.randrange(1, 6), -7])
        presets = {index: rng.getrandbits(16)
                   for index in rng.sample(range(BLOCK_WORDS), rng.randrange(0, 10))}
        cases.append(Case(machine, stride=rng.randrange(1, 13), row=row, col=col,
                          presets=presets, grid=rng.randrange(16) != 0,
                          cells=rng.randrange(16) != 0))
    return cases[:count]


def describe(case):
    """One line naming the case, for a failure message."""
    return (f"rec {case.rec:#x}, stride {case.stride}, row {case.row}, "
            f"col {case.col}, cells {'on' if case.cells else 'null'}")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261222)
    parser.add_argument("--count", type=int, default=40)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    cases = fixed_cases(machine)
    cases += random_cases(random.Random(args.seed), machine,
                          max(0, args.count - len(cases)))
    for index, case in enumerate(cases):
        try:
            verify(machine, case)
        except (CaseFailure, RuntimeError) as exc:
            raise SystemExit(f"case {index} failed: {describe(case)}: {exc}") from None
        if args.count <= 16:
            print(f"case {index} ok")
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} {NAME}")
    if args.mutation_check:
        for claim in CLAIMS:
            caught = None
            for index, case in enumerate(cases):
                try:
                    verify(machine, case, claim)
                except (CaseFailure, RuntimeError) as exc:
                    caught = f"case {index}: {exc}"
                    break
            if caught is None:
                raise SystemExit(f"UNCATCHED FUN_{FUNC:08x}.{claim}")
            print(f"caught FUN_{FUNC:08x}.{claim} — {caught}"[:190])
        print("mutants ok")


if __name__ == "__main__":
    main()