# SPDX-License-Identifier: GPL-3.0-or-later
"""Src/SubTile.cpp's diamond scan: FUN_0060d7e0.

Run: cd tools/emu && .venv/bin/python subtile_holes.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0060d7e0

`FUN_0060d7e0` (90 bytes, 0x60d7e0..0x60d839) answers whether a 0x200-byte
subtile has a hole in its isometric window.  The buffer arrives in `EAX`, there
is no stack argument and no call:

    0060d7e3  XOR EDI,EDI                  ; the row, 0..15
    0060d7e7  LEA ESI,[EDI + 0xe]          ; the window's start on this row
    0060d7ea  MOV ECX,4                    ; its length
    0060d7f6  LEA EDX,[ESI + EBX]          ; the row's start in the buffer
    0060d800  CMP byte ptr [EDX + EAX],0   ; a zero byte is a hole
    0060d804  JE  0x60d831                 ; answer 1
    0060d80d  ADD EBX,0x20                 ; the next row
    0060d810  CMP EDI,7                    ; the window widens down to row 7
    0060d815  SUB ESI,2 / ADD ECX,4        ;   start -2, length +4
    0060d81d  ADD ESI,2 / SUB ECX,4        ; and narrows back after it
    0060d826  CMP EDI,0xf

So the window is `+0xe` and four bytes on row 0, `0x0` and 0x20 bytes on row 7,
and it narrows back to nothing: row 14 is the last one scanned (`+0xe`, four
bytes) and the 16th row is not read at all.  A hole outside the window is not
seen.  The answer is
1 for a hole and 0 for a buffer whose window is all non-zero.
"""
import sys

import _tile_rig as rig

FUNC = 0x60D7E0
NAME = "subtile_has_holes"
SHA256 = rig.SHA256

MUTATIONS = (
    "eight_rows",
    "narrow_first",
    "start_0x0",
    "length_0x20",
    "answer_inverted",
    "answer_one",
    "skip_row_0",
    "off_by_one",
    "odd_rows_only",
    "widening_every_row",
)


def window():
    """(row, start, length) for the sixteen rows, in order."""
    start, length, out = 0x0E, 4, []
    for row in range(16):
        out.append((row, start, length))
        if row < 7:
            start, length = start - 2, length + 4
        elif row < 15:
            start, length = start + 2, length - 4
    return out


class Model:
    """A zero byte in the window answers 1; the window widens to the middle row and narrows back."""

    def __init__(self):
        self.defect = None

    def rows(self):
        rows = window()
        if self.defect == "eight_rows":
            rows = rows[:8]
        if self.defect == "skip_row_0":
            rows = rows[1:]
        if self.defect == "odd_rows_only":
            rows = [r for r in rows if r[0] % 2]
        if self.defect == "widening_every_row":
            start, length, rows = 0x0E, 4, []
            for row in range(16):
                rows.append((row, start, length))
                start, length = max(0, start - 2), length + 4
        if self.defect == "narrow_first":
            start, length, rows = 0x0E, 4, []
            for row in range(16):
                rows.append((row, start, length))
                if row < 8:
                    start, length = start + 2, max(4, length - 4)
                else:
                    start, length = start - 2, length + 4
        return rows

    def run(self, case):
        return self.body(case)

    def body(self, case):
        buffer = case.buffer
        for row, start, length in self.rows():
            base = row * rig.SIDE
            if self.defect == "start_0x0":
                start = 0
            if self.defect == "length_0x20":
                length = 0x20
            if self.defect == "off_by_one":
                start += 1
            for column in range(length):
                index = base + start + column
                if index >= len(buffer):
                    continue
                if buffer[index] == 0:
                    if self.defect == "answer_inverted":
                        return rig.Run(0, (), ())
                    return rig.Run(1, (), ())
        if self.defect == "answer_one":
            return rig.Run(1, (), ())
        return rig.Run(0 if self.defect != "answer_inverted" else 1, (), ())


def cases(count):
    """Full, empty and one-hole buffers, the holes on the window's edges and outside it."""
    def buffer_with(holes):
        data = bytearray(b"\x11" * 0x200)
        for index in holes:
            data[index] = 0
        return bytes(data)

    shapes = [
        ("no holes", []),
        ("every byte zero", list(range(0x200))),
        ("row 0, first window byte", [0x00 + 0x0E]),
        ("row 0, one byte before", [0x00 + 0x0D]),
        ("row 0, one byte after", [0x00 + 0x12]),
        ("row 7, first byte", [7 * 0x20 + 0x00]),
        ("row 7, last byte", [7 * 0x20 + 0x1F]),
        ("row 7, corner + 1", [7 * 0x20 + 0x20]),
        ("row 8, first window byte", [8 * 0x20 + 0x02]),
        ("row 10, last window byte", [10 * 0x20 + 0x13]),
        ("row 12, middle of the window", [12 * 0x20 + 0x11]),
        ("row 14, first window byte", [14 * 0x20 + 0x0E]),
        ("row 14, one byte past the window", [14 * 0x20 + 0x12]),
        ("row 15, outside the window", [15 * 0x20 + 0x10]),
        ("row 3, middle", [3 * 0x20 + 0x10]),
        ("outside every window", [0x00, 0x01, 0x1FE, 0x1FF]),
    ]
    out = []
    for index in range(max(count, len(shapes))):
        label, holes = shapes[index % len(shapes)]
        out.append(rig.Case(label=label, buffer=buffer_with(holes)))
    return out


def setup(world, case):
    """The buffer the scan reads, written into the first block."""
    block = world.blocks[0]
    world.e.mu.mem_write(block, case.buffer)
    return block


def real_run(world, func, case, block):
    """Run game.exe's body with the buffer in EAX."""
    result = world.e.call(func, regs={"eax": block})
    return rig.Run(result & rig.MASK, (), tuple(world.calls))


if __name__ == "__main__":
    sys.exit(rig.cli(FUNC, NAME, SHA256, Model, cases, MUTATIONS, real_run, setup))
