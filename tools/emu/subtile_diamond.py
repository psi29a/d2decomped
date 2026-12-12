# SPDX-License-Identifier: GPL-3.0-or-later
"""Src/SubTile.cpp's diamond: FUN_0060d9c0.

Run: cd tools/emu && .venv/bin/python subtile_diamond.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0060d9c0

`FUN_0060d9c0` (190 bytes, 0x60d9c0..0x60da7b) packs the isometric window of a
0x200-byte subtile into a 0x100-byte buffer and fills a descriptor for it:
`[EBP+8]` the descriptor, `[EBP+0xc]` the source (`RET 8`).

    0060d9d5  MOV ECX,0x100 / CALL 0x40b380    ; the buffer (file 0x6e61f8, line 0x185)
    0060da04  PUSH 0x100 / PUSH 0 / PUSH EDI / CALL 0x681ef0   ; memset(buffer, 0, 0x100)
    0060da1e  MOV EBX,0xe ; MOV ESI,4          ; the window, as FUN_0060d7e0 scans it
    0060da28  MOV EAX,[EBP + 0xc]              ; the source, advanced 0x20 a row
    0060da2c  LEA ECX,[EBX + EAX] ; ... CALL 0x6829c0          ; memcpy(out, source + window, length)
    0060da42  CMP EAX,7                        ; widen to row 7, then narrow
    0060da68  MOV word ptr [EAX + 8],1         ; the descriptor: 1, 0x100, the buffer
    0060da6e  MOV word ptr [EAX + 0xa],0x100
    0060da74  MOV [EAX + 0x10],EDX

The fifteen scanned rows (row 14 is the last, `+0xe` and four bytes; row 15 is
not read, as in `FUN_0060d7e0`) give 0x100 bytes: four, eight, ... 0x20, ...
four.  The descriptor's other bytes are left as they were.  The `memset` of the
buffer is redundant — the fifteen rows write all 0x100 bytes — so the oracle
does not claim to see it; it checks the bytes and the descriptor.
"""
import struct
import sys

import _tile_rig as rig

FUNC = 0x60D9C0
NAME = "subtile_diamond"
SHA256 = rig.SHA256

MUTATIONS = (
    "drop_last_row",
    "eight_rows",
    "narrow_first",
    "row_stride",
    "memset_after_pack",
    "size_0x200",
    "size_0x0f",
    "descriptor_flag_zero",
    "buffer_at_8",
    "window_start_zero",
    "desc_untouched",
    "clears_untouched",
    "untouched_at_zero",
)


def window():
    """(row, start, length) for the rows the pack reads, in order."""
    start, length, out = 0x0E, 4, []
    for row in range(16):
        out.append((row, start, length))
        if row < 7:
            start, length = start - 2, length + 4
        elif row < 15:
            start, length = start + 2, length - 4
    return out


class Model:
    """The scanned rows packed end to end, a zeroed 0x100 buffer and the 1 / 0x100 / buffer descriptor."""

    def __init__(self):
        self.defect = None

    def rows(self):
        rows = window()
        if self.defect == "eight_rows":
            rows = rows[:8]
        if self.defect == "narrow_first":
            start, length, rows = 0x0E, 4, []
            for row in range(16):
                rows.append((row, start, length))
                if row < 8:
                    start, length = start + 2, max(0, length - 4)
                else:
                    start, length = start - 2, length + 4
        return rows

    def run(self, case):
        return self.body(case)

    def body(self, case):
        block = case.answers["block"]
        packed = bytearray()
        stride = 0x40 if self.defect == "row_stride" else rig.SIDE
        for row, start, length in self.rows():
            if self.defect == "window_start_zero":
                start = 0
            base = row * stride + start
            packed.extend(case.buffer[base:base + length])
        if self.defect == "drop_last_row":
            packed = packed[:-4]
        out = bytearray(b"\x00" * 0x100)
        out[:min(len(packed), 0x100)] = packed[:0x100]
        if self.defect == "memset_after_pack":
            out = bytearray(b"\x00" * 0x100)
        flag = 0 if self.defect == "descriptor_flag_zero" else 1
        size = 0x200 if self.defect == "size_0x200" else (0x0F if self.defect == "size_0x0f" else 0x100)
        pointer = block + 8 if self.defect == "buffer_at_8" else block
        if self.defect == "desc_untouched":
            pointer = 0
        descriptor = bytearray(b"\xee" * rig.DESCRIPTOR)
        if self.defect in ("clears_untouched", "untouched_at_zero"):
            descriptor = bytearray(rig.DESCRIPTOR)
        descriptor[8:10] = struct.pack("<H", flag)
        descriptor[0xA:0xC] = struct.pack("<H", size)
        descriptor[0x10:0x14] = struct.pack("<I", pointer)
        return rig.Run(case.answers["desc"], (bytes(descriptor), bytes(out)), (("ALLOC", 0x100, block),))


def cases(count):
    """Windows filled from a walking pattern, plus the all-zero and all-ones edges."""
    shapes = [
        ("walking pattern", lambda i: (i * 5 + 1) & 0xFF),
        ("all ones", lambda i: 0x11),
        ("all zero", lambda i: 0x00),
        ("all 0xff", lambda i: 0xFF),
        ("row index", lambda i: i // 0x20),
    ]
    out = []
    for index in range(max(count, len(shapes) * 3)):
        label, fill = shapes[index % len(shapes)]
        buffer = bytes(fill(i) for i in range(0x200))
        out.append(rig.Case(label=label, buffer=buffer, answers={"BLOCKS": 1}))
    return out


def setup(world, case):
    """The source in the second block, the descriptor in the third; the allocator hands out the first."""
    e = world.e
    source, desc, block = world.blocks[1], world.blocks[2], world.blocks[0]
    e.mu.mem_write(source, case.buffer)
    e.mu.mem_write(desc, b"\xee" * rig.DESCRIPTOR)
    case.answers.update({"block": block, "desc": desc, "source": source})
    return (desc, source, block)


def real_run(world, func, case, context):
    """Run game.exe's body and collect the descriptor and the packed buffer."""
    desc, source, block = context
    e = world.e
    result = e.call(func, desc, source)
    fields = (e.read(desc, rig.DESCRIPTOR), e.read(block, 0x100))
    return rig.Run(result & rig.MASK, fields, tuple(world.calls))


if __name__ == "__main__":
    sys.exit(rig.cli(FUNC, NAME, SHA256, Model, cases, MUTATIONS, real_run, setup))
