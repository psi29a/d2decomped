# SPDX-License-Identifier: GPL-3.0-or-later
"""Src/SubTile.cpp's subtile encoder: FUN_0060d840.

Run: cd tools/emu && .venv/bin/python subtile_encode.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0060d840

`FUN_0060d840` (376 bytes, 0x60d840..0x60d9b7) turns a 0x200-byte subtile into
its run-length form, one row at a time.  The pixels arrive in `EAX`, the
descriptor is the one stack word (`ret 4`).

    0060d855  MOV ECX,0x5af / CALL 0x40b380   ; the scratch output, line 0x128
    0060d896  LEA EBX,[EDI + 0x20]            ; the first row's end
    0060d8b8  CALL 0x0060d310                 ; CL 0: the row's leading zeros
    0060d8d3  MOV [ESI],AL                    ; 0x7f zeros are a byte of their own
    0060d8eb  CALL 0x0060d3a0                 ; byte 0: the row's literals
    0060d8f3  MOV [ESI],DL / MOV [ESI + 1],AL ; the zero count, then the literals'
    0060d901  the literals, copied by hand
    0060d91c  MOV [ESI],0 / MOV [ESI + 1],0   ; the row's end: two zero bytes
    0060d935  CMP [EBP - 8],0xf               ; fifteen rows, not sixteen

A row is a sequence of `[zeros][literals][the literals]` tokens ending in
`0x00 0x00`; a run of exactly 0x7f zeros is the single byte `0x7f`.  The body
never looks at row 15, the same row the isometric window stops at.  The
compressed bytes are copied into a block of their own (`0x10000` is fatal,
line 0x166), the descriptor gets flags bits 0 and 2 set and the size in its
`+0xa` word, and the scratch block is freed.
"""
import struct
import sys

import _codec_rig as rig

FUNC = 0x60D840
NAME = "subtile_encode"

MUTATIONS = (
    "sixteen_rows",
    "fourteen_rows",
    "row_start_at_zero",
    "row_stride_0x10",
    "token_order_swapped",
    "no_row_end",
    "no_zero_count",
    "flags_or_one",
    "size_not_stored",
    "data_not_copied",
    "copy_one_byte_short",
    "skips_row_7",
)


class Model:
    """Fifteen rows of [zeros][literals][literals] tokens, each ended by 0,0."""

    def __init__(self):
        self.defect = None

    def run(self, case):
        return self.body(case)

    def row(self, data, start, end, out):
        """One row's tokens, in the order the body writes them."""
        index = start
        while True:
            count, limit = 0, 0x7F
            while index < end and count < limit and data[index] == 0:
                index, count = index + 1, count + 1
            if index == end:
                first, second = 1, 0
            else:
                first = 0
                walk = index
                while walk < end and data[walk] == 0:
                    walk += 1
                second = 1 if walk == end else 0
            if first or second:
                if self.defect != "no_row_end":
                    out += b"\x00\x00"
                return
            if count == 0x7F:
                out.append(0x7F)
                continue
            literals, walk = 0, index
            while walk < end and literals < 0x7F and data[walk] != 0:
                walk, literals = walk + 1, literals + 1
            first = walk == end
            skip = walk
            while skip < end and data[skip] == 0:
                skip += 1
            second = skip == end
            token = [count, literals] if self.defect != "token_order_swapped" else [literals, count]
            if self.defect == "no_zero_count":
                token = [literals]
            out += bytes(token) + data[index:index + literals]
            index = walk
            if first or second:
                if self.defect != "no_row_end":
                    out += b"\x00\x00"
                return

    def body(self, case):
        data = case.buffer
        out = bytearray()
        rows = 16 if self.defect == "sixteen_rows" else (14 if self.defect == "fourteen_rows" else 15)
        stride = 0x10 if self.defect == "row_stride_0x10" else 0x20
        for row in range(rows):
            if self.defect == "skips_row_7" and row == 7:
                continue
            start = 0 if self.defect == "row_start_at_zero" else row * stride
            self.row(data, start, min(start + stride, len(data)), out)
        size = len(out)
        if self.defect == "copy_one_byte_short":
            size -= 1
        flags = case.desc[2] | (1 if self.defect == "flags_or_one" else 5)
        new_size = 0 if self.defect == "size_not_stored" else size
        copied = b"" if self.defect == "data_not_copied" else bytes(out)
        calls = (("ALLOC", 0x5AF), ("ALLOC", max(size, 1)), ("FREE", "block0"))
        first, second, third = case.desc[0], case.desc[1], case.desc[3]
        return rig.Run(0, out=copied, desc=(first, second, flags, new_size, third), calls=calls)


def shapes():
    """The subtile patterns the encoder has to tokenise."""
    blank = bytes(0x200)
    solid = bytes([0x11]) * 0x200
    half = bytes([0x00]) * 0x100 + bytes([0x22]) * 0x100
    one_row = bytes([0x33]) * 0x20 + bytes(0x1E0)
    last_rows = bytes(0x1C0) + bytes([0x44]) * 0x20 + bytes(0x20)
    sparse = bytearray(0x200)
    for index in range(0, 0x200, 0x40):
        sparse[index] = 0x77
    zeros_7f = bytearray(0x200)
    for index in range(0x7F):
        zeros_7f[index] = 0x55
    triples = bytearray(0x200)
    for index in range(0, 0x200, 3):
        triples[index] = 0x11
    return [
        ("all zeros", blank),
        ("all literals", solid),
        ("a hundred zeros then literals", half),
        ("only rows 12 and 13", last_rows),
        ("one literal per row", one_row),
        ("one pixel every row, every other pixel", sparse),
        ("0x7f literals then zeros", bytes(zeros_7f)),
        ("a literal every third byte", bytes(triples)),
    ]


def cases(count):
    shapes_ = shapes()
    out = []
    for index in range(max(count, len(shapes_))):
        label, buffer = shapes_[index % len(shapes_)]
        out.append(rig.Case(label=label, buffer=buffer, desc=(0x1111, 0x2222, 0x0010, 0x3333),
                            answers={"BLOCKS": 2}))
    return out


def setup(world, case):
    """The subtile in the first block, the descriptor in the second; the scratch and the copy follow."""
    source, desc = world.blocks[0], world.blocks[1]
    world.e.mu.mem_write(source, case.buffer)
    world.e.mu.mem_write(desc, struct.pack("<IIHHII", case.desc[0], case.desc[1], case.desc[2],
                                           0, case.desc[3], 0))
    case.blocks = [world.blocks[2], world.blocks[3]]
    return source, desc


def real_run(world, func, case, context):
    """Run game.exe's encoder, then read the descriptor and the compressed bytes."""
    source, desc = context
    world.e.call(func, desc, regs={"eax": source})
    raw = world.e.read(desc, 0x14)
    first, second = struct.unpack("<II", raw[:8])
    flags, size = struct.unpack("<HH", raw[8:12])
    third = struct.unpack("<I", raw[0xC:0x10])[0]
    data = struct.unpack("<I", raw[0x10:0x14])[0]
    out = world.e.read(data, size) if size else b""
    return rig.Run(0, out=out, desc=(first, second, flags, size, third), calls=rig.call_names(world.calls))


if __name__ == "__main__":
    sys.exit(rig.cli(FUNC, NAME, Model, cases, MUTATIONS, real_run, setup))
