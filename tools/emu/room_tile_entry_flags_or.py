# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's room tile-entry flag OR, FUN_0064c700.

Run: cd tools/emu; .venv/bin/python -u room_tile_entry_flags_or.py --exe ../../../deps/bin/game.exe --mutation-check

# gaps-runs: 0064c700

Read from the disassembly (0x64c700..0x64c77e, RET 8) and from collision.md
("The grid (FUN_0064c900)"): the room's collision grid record keeps a word
row stride at +8 and the u16 cell array at +0x20, the two words the siblings
room_tile_flags_or (0x64c580) and room_tile_flags_andnot (0x64c640) read too.
EAX is the subtile row and ECX the subtile column; the two stack words are
the grid record (+8) and the flag word (+0xc). Each coordinate clamps at 0
(SETLE and AND at 0x64c71d..0x64c739), a signed guard (CMP/JGE at 0x64c73e
and 0x64c758) stops the rows or the columns when coordinate + 5 wraps past
0x7fffffff, and a coordinate in -4..-1 trims its run to coordinate + 5.
The body ORs the flag word into the word at (row + i) * stride + (col + j)
of the cell array over the kept runs, and answers the column end (col + 5)
after the writes, the row end (EAX + 5) on the row guard, the clamped column
on the column guard, or the incoming EAX when the record or the cells read
null. ESI, EBX, EDI and EBP come back as they went in; RET 8 pops the two
words, so ESP lands on the entry stack. The caller FUN_0064c790 at 0x64c839
builds the word from the tile entry's own flags (bit 0x02 -> 0x10, 0x40 ->
0x01, 0x80 -> 0x04) and passes the clipped row and column (collision.md).
Run by tools/emu/room_tile_entry_flags_or.py (--mutation-check), which rigs
the record and a guarded cell span and reads the span back after the run.
Re-check with "$GHIDRA_INSTALL_DIR/support/analyzeHeadless" ... -postScript
Disasm 0x64c700 0x64c780.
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

FUNC = 0x64C700
NAME = "room_tile_entry_flags_or"
GRID = 0x8                                    # the record's word row stride
GRID_ALT = 0xC                                # a word the bent model may pick up
CELLS = 0x20                                  # the record's u16 cell array
REC_BLOCK = 0x28                              # bytes the rig gives the record
PRE_WORDS = 8                                 # words of fill before the array
BLOCK_WORDS = 400                             # words of cell array the rig maps
POST_WORDS = 16                               # words of fill after the array
SPAN_WORDS = PRE_WORDS + BLOCK_WORDS + POST_WORDS
PRE_FILL = 0xE5E5
CELL_FILL = 0xF0F0
POST_FILL = 0xD9D9
ENTRY_EBX = 0x12345678                        # a register the run must restore
ENTRY_ESI = 0x9ABCDEF0
ENTRY_EDI = 0x51525354
ENTRY_EBP = 0x77777777
MASK = 0xFFFFFFFF
CALL_LIMIT = 200000
FINAL_ESP = emu.STACK + emu.STACK_SIZE - 0x1000

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"

CLAIMS = (
    "rows_four",
    "cols_short",
    "row_start_plus_one",
    "col_start_plus_one",
    "stride_plus_one",
    "stride_from_wrong_field",
    "word_plus_one",
    "or_is_and",
    "or_is_assign",
    "or_is_xor",
    "n1_n2_swapped",
    "clamp_row_unsigned",
    "clamp_col_unsigned",
    "row_guard_off",
    "col_guard_off",
    "null_grid_ignored",
    "null_cells_ignored",
    "eax_wrong",
    "ebx_not_restored",
    "esi_not_restored",
    "edi_not_restored",
    "ebp_clobbered",
    "ret_pops_wrong",
)


class CaseFailure(Exception):
    pass


def s32(value):
    """A 32-bit value read as a signed integer, the way CMP/JGE read it."""
    value &= MASK
    return value - 0x100000000 if value >= 0x80000000 else value


class Case:
    """One call: a grid record, a flag word, a row and a column input."""

    def __init__(self, machine, stride=4, row=0, col=0, word=1, presets=None,
                 grid=True, cells=True):
        self.stride = stride
        self.row = row                        # the signed input the body takes in EAX
        self.col = col                        # the signed input the body takes in ECX
        self.word = word & 0xFFFF
        self.presets = dict(presets or {})
        self.rec = machine.alloc(REC_BLOCK) if grid else 0
        self.block = machine.alloc(SPAN_WORDS * 2)
        self.cells = self.block + PRE_WORDS * 2 if cells else 0

    def pre_value(self, index):
        """The word the rig writes at span index, before the call."""
        if index < PRE_WORDS:
            return PRE_FILL
        if index >= PRE_WORDS + BLOCK_WORDS:
            return POST_FILL
        return self.presets.get(index - PRE_WORDS, CELL_FILL)

    def pre_at(self, address):
        """The pre-call word at an address, or None when it sits outside the span."""
        index = (address - self.block) // 2
        if 0 <= index < SPAN_WORDS:
            return self.pre_value(index)
        return None

    def arm(self, machine):
        """Write the record and the guarded cell span the call reads."""
        if self.rec:
            machine.w32(self.rec + GRID, self.stride)
            machine.w32(self.rec + GRID_ALT, self.stride + 3)
            machine.w32(self.rec + CELLS, self.cells)
        for index in range(SPAN_WORDS):
            machine.mu.mem_write(self.block + index * 2,
                                 struct.pack("<H", self.pre_value(index)))


def simulate(case, claim=None):
    """What one call leaves: the region words ORed and the EAX at the RET."""
    row_in = case.row
    col_in = case.col
    if case.rec == 0:
        if claim != "null_grid_ignored":
            return {}, row_in & MASK
        stride, cells = 0, 0
    elif case.cells == 0:
        if claim != "null_cells_ignored":
            return {}, row_in & MASK
        stride, cells = case.stride, 0
    else:
        stride = case.stride + 3 if claim == "stride_from_wrong_field" else case.stride
        cells = case.cells
    if claim == "stride_plus_one":
        stride += 1
    row = max(row_in, 0)
    col = max(col_in, 0)
    if claim == "clamp_row_unsigned":
        row = row_in & MASK
    if claim == "clamp_col_unsigned":
        col = col_in & MASK
    if claim == "n1_n2_swapped":
        row, col = col, row
    row_end = (row_in + 5) & MASK
    col_end = (col_in + 5) & MASK
    row_stop = s32(row) >= s32(row_end)
    col_stop = s32(col) >= s32(col_end)
    if claim == "row_guard_off":
        row_stop = False
    if claim == "col_guard_off":
        col_stop = False
    rows = 0 if row_stop else (row_end - row) & MASK
    cols = 0 if col_stop else (col_end - col) & MASK
    if claim == "rows_four" and rows:
        rows = 4
    if claim == "cols_short" and cols:
        cols -= 1
    row_start = row + 1 if claim == "row_start_plus_one" else row
    col_start = col + 1 if claim == "col_start_plus_one" else col
    word_or = case.word
    if claim == "word_plus_one":
        word_or = (case.word + 1) & 0xFFFF
    writes = {}
    for i in range(rows):
        row_addr = (cells + (2 * stride * (row_start + i)) & MASK) & MASK
        for t in range(cols):
            address = (row_addr + 2 * ((col_start + t) & MASK)) & MASK
            pre = case.pre_at(address)
            base = 0 if pre is None else pre
            if claim == "or_is_and":
                want = base & word_or
            elif claim == "or_is_assign":
                want = word_or
            elif claim == "or_is_xor":
                want = base ^ word_or
            else:
                want = base | word_or
            writes[address] = want
    if row_stop:
        want_eax = row_end
    elif col_stop:
        want_eax = col & MASK
    else:
        want_eax = col_end
    if claim == "eax_wrong":
        want_eax = 0
    return writes, want_eax


def verify(machine, case, claim=None):
    """One real call against the model, or against a bent model when claimed."""
    case.arm(machine)
    writes, want_eax = simulate(case, claim)
    machine.call(FUNC, case.rec, case.word, ecx=case.col & MASK,
                 limit=CALL_LIMIT,
                 regs={"eax": case.row & MASK, "ebx": ENTRY_EBX,
                       "esi": ENTRY_ESI, "edi": ENTRY_EDI, "ebp": ENTRY_EBP})
    mu = machine.mu
    diffs = []
    for index in range(SPAN_WORDS):
        address = case.block + index * 2
        want = writes.get(address, case.pre_value(index))
        got = machine.r16(address)
        if got != want:
            diffs.append(f"the word at span +{index} left at {got:#x}, "
                         f"the model wants {want:#x}")
    got = mu.reg_read(UC_X86_REG_EAX)
    if got != want_eax:
        diffs.append(f"EAX left at {got:#x}, the model wants {want_eax:#x}")
    for name, register, keep in (("EBX", UC_X86_REG_EBX, ENTRY_EBX),
                                 ("ESI", UC_X86_REG_ESI, ENTRY_ESI),
                                 ("EDI", UC_X86_REG_EDI, ENTRY_EDI)):
        wanted = 0 if claim == name.lower() + "_not_restored" else keep
        got = mu.reg_read(register)
        if got != wanted:
            diffs.append(f"{name} left at {got:#x}, the model wants {wanted:#x}")
    wanted = 0 if claim == "ebp_clobbered" else ENTRY_EBP
    got = mu.reg_read(UC_X86_REG_EBP)
    if got != wanted:
        diffs.append(f"EBP left at {got:#x}, the model wants {wanted:#x}")
    want_esp = FINAL_ESP + 4 if claim == "ret_pops_wrong" else FINAL_ESP
    got = mu.reg_read(UC_X86_REG_ESP)
    if got != want_esp:
        diffs.append(f"ESP left at {got:#x}, the model wants {want_esp:#x}")
    if mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        diffs.append(f"the run stopped at {mu.reg_read(UC_X86_REG_EIP):#x}")
    if diffs:
        raise CaseFailure("; ".join(diffs[:6]))


def fixed_cases(machine):
    """The cases that pin each part of the reading."""
    return [
        Case(machine),                                              # 5x5 at (0, 0)
        Case(machine, stride=5, row=2, col=3, word=0x8001),         # a region inside the span
        Case(machine, grid=False, row=7, word=1),                   # a null record, a no-op
        Case(machine, cells=False, row=1, word=2),                  # null cells, a no-op
        Case(machine, stride=3, row=1, col=2, word=0x8000,
             presets={0: 0xFFFF, 5: 0x1234, 9: 0xFFFF}),            # words with bits already on
        Case(machine, row=-1, col=2, word=4),                       # the row clamps, 4 rows
        Case(machine, row=3, col=-1, word=8),                       # the column clamps, 4 columns
        Case(machine, row=0x7FFFFFFF, col=2, word=0x10),            # the row guard, no writes
        Case(machine, row=1, col=0x7FFFFFFF, word=0x20),            # the column guard, no writes
        Case(machine, row=0x7FFFFFFB, col=0, word=0x40),            # the guard's wrap boundary
        Case(machine, word=0),                                      # the zero word leaves cells as they are
        Case(machine, row=-4, col=-4, word=1),                      # a 1x1 region at (0, 0)
        Case(machine, row=-5, col=0, word=1),                       # the row guard at -5
        Case(machine, row=1, col=-5, word=1),                       # the column guard at -5
    ]


def random_cases(rng, machine, count):
    """Calls with other strides, words, presets and coordinate inputs."""
    cases = []
    for _ in range(count):
        row = rng.choice([rng.randrange(0, 25), rng.randrange(0, 25),
                          -rng.randrange(1, 5), -5])
        col = rng.choice([rng.randrange(0, 25), rng.randrange(0, 25),
                          -rng.randrange(1, 5), -5])
        presets = {index: rng.getrandbits(16)
                   for index in rng.sample(range(BLOCK_WORDS),
                                           rng.randrange(0, 10))}
        cases.append(Case(machine, stride=rng.randrange(1, 13), row=row, col=col,
                          word=rng.getrandbits(16), presets=presets,
                          grid=rng.randrange(16) != 0, cells=rng.randrange(16) != 0))
    return cases[:count]


def describe(case):
    """One line naming the case, for a failure message."""
    return (f"rec {case.rec:#x}, stride {case.stride}, row {case.row}, "
            f"col {case.col}, word {case.word:#x}, "
            f"cells {'on' if case.cells else 'null'}")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261217)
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