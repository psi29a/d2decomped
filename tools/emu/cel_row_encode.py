# SPDX-License-Identifier: GPL-3.0-or-later
"""SRC/CelCmp.cpp's cel row encoder: FUN_00606a10.

Run: cd tools/emu && .venv/bin/python cel_row_encode.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00606a10

`FUN_00606a10` (237 bytes, 0x606a10..0x606afc) encodes 8-bit rows into the
tokens a DC6 frame stores: a run of zeros as one byte `0x80 | count`, a run of
literals as their count and then the bytes, and `0x80` at every row's end.  The
pixels arrive in `EAX`; five stack words (`ret 0x14`): pitch, rows, flags, the
answer's start and its size.

    00606a1a  LEA ECX,[EBX + EBX + 1] / IMUL ECX,[EBP + 0xc]   ; pitch*2+1 per row
    00606a2f  CALL 0x40b380                                    ; the output, line 0x25
    00606a34  TEST byte [EBP + 0x10],1                          ; bit 0: walk down
    00606a46  EDI += (rows - 1) * pitch / NEG EBX               ; else start at the last row, walk up
    00606a80  CALL 0x0060d280 (EDI, limit, 0x7f, &first, &second)   ; the row's zeros
    00606a95  OR AL,0x80 / MOV [ESI],AL                         ; 0x80|count
    00606aa3  CALL 0x0060d3a0 (EDI, limit, 0, 0x7f, &first, &second) ; the row's literals
    00606aaa  MOV [ESI],AL / the literals
    00606ad2  MOV [ESI],0x80                                    ; the row's end
    00606ae2  CMP [EBP - 4],[EBP + 0xc]                         ; rows times

The two scans differ in when a row ends: the zero run ends it when either flag
is set (its run, or the zeros after it, reached the limit), the literal run only
when its own run did — a row whose literals are followed by zeros is closed by
the next pass's zero scan.  The output block is freed by nobody here: the caller
owns it.  `FUN_0060b7c0` and the kind-0 writers of the cel tables call it.
"""
import struct
import sys

import _codec_rig as rig

FUNC = 0x606A10
NAME = "cel_row_encode"

MUTATIONS = (
    "no_row_end",
    "zero_token_no_bit",
    "rows_off_by_one",
    "walk_down_inverted",
    "pitch_ignored",
    "size_off_by_one",
    "size_one_short",
    "out_not_stored",
    "start_last_row_always",
)


class Model:
    """Zero runs as 0x80|n, literals as n then the bytes, 0x80 at each row's end."""

    def __init__(self):
        self.defect = None

    def run(self, case):
        return self.body(case)

    def body(self, case):
        pitch, rows = case.pitch, case.rows
        data = case.pixels
        down = bool(case.flags & 1)
        if self.defect == "walk_down_inverted":
            down = not down
        out = bytearray()
        index = 0 if down else (rows - 1) * pitch
        if self.defect == "start_last_row_always":
            index = (rows - 1) * pitch
        stride = pitch if down else -pitch
        row = 0
        limit = index + pitch
        while row < rows:
            if self.defect == "pitch_ignored":
                limit = len(data)
            start = index
            if not 0 <= index < len(data):
                break
            while True:
                if index < min(limit, len(data)) and data[index] == 0:
                    count, cap = 0, 0x7F
                    while index < min(limit, len(data)) and count < cap and data[index] == 0:
                        index, count = index + 1, count + 1
                    if index >= limit:
                        first, second = 1, 0
                    else:
                        first = 0
                        walk = index
                        while walk < min(limit, len(data)) and data[walk] == 0:
                            walk += 1
                        second = 1 if walk >= limit else 0
                    if first or second:
                        break
                    if self.defect == "zero_token_no_bit":
                        out.append(count)
                    else:
                        out.append(count | 0x80)
                walk, literals = index, 0
                while walk < min(limit, len(data)) and literals < 0x7F and data[walk] != 0:
                    walk, literals = walk + 1, literals + 1
                out.append(literals)
                out += data[index:index + literals]
                index = walk
                ended = walk >= limit or walk >= len(data)
                if ended:
                    break
            if self.defect != "no_row_end":
                out.append(0x80)
            row += 1
            index = start + stride
            limit = index + pitch
        if self.defect == "rows_off_by_one":
            out.append(0x80)
        size = len(out)
        if self.defect == "size_off_by_one":
            size += 1
        if self.defect == "size_one_short":
            size -= 1
        answer = "new" if self.defect != "out_not_stored" else "left"
        calls = (("ALLOC", (pitch * 2 + 1) * rows),)
        return rig.Run(0, out=bytes(out), desc=(size, answer), calls=calls)


def shapes():
    """(label, pitch, rows, flags, pixels) blocks the encoder has to tokenise."""
    def block(pitch, rows, rows_data):
        out = bytearray()
        for row in rows_data:
            out += row + bytes(pitch - len(row))
        return bytes(out)

    return [
        ("one row of zeros", 0x20, 1, 1, bytes(0x20)),
        ("one row of literals", 0x20, 1, 1, bytes([0x11]) * 0x20),
        ("two rows, zeros then literals", 0x20, 2, 1, block(0x20, 2, [bytes(0x20), bytes([0x22]) * 0x20])),
        ("two rows, literals then zeros", 0x20, 2, 1, block(0x20, 2, [bytes([0x33]) * 0x20, bytes(0x20)])),
        ("walking up, three rows", 0x10, 3, 0, block(0x10, 3, [bytes([0x44]) * 0x10, bytes(0x10), bytes([0x55]) * 0x08])),
        ("walking down, three rows", 0x10, 3, 1, block(0x10, 3, [bytes([0x66]) * 0x10, bytes(0x10), bytes([0x77]) * 0x04])),
        ("a literal then zeros", 0x10, 1, 1, bytes([0x01]) + bytes(0x0F)),
        ("zeros then a literal", 0x10, 1, 1, bytes(0x0F) + bytes([0x02])),
        ("sixteen rows of a pixel each", 0x08, 16, 1, bytes([0x09, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00]) * 16),
    ]


def cases(count):
    shapes_ = shapes()
    out = []
    for index in range(max(count, len(shapes_))):
        label, pitch, rows, flags, pixels = shapes_[index % len(shapes_)]
        out.append(rig.Case(label=label, pixels=pixels, pitch=pitch, rows=rows, flags=flags,
                            answers={"BLOCKS": 1}))
    return out


def setup(world, case):
    """The pixels the encoder reads, then the block its output goes to."""
    source = world.blocks[0]
    world.e.mu.mem_write(source, case.pixels)
    case.blocks = [world.blocks[1]]
    return source, world.blocks[2]


def real_run(world, func, case, context):
    """Run game.exe's body and read back the answer's start and size."""
    source, ask = context
    world.e.call(func, case.pitch, case.rows, case.flags, ask, ask + 4, regs={"eax": source})
    out_start = world.e.r32(ask)
    size = world.e.r32(ask + 4)
    state = "new" if out_start == world.blocks[1] else ("left" if out_start == 0xCCCCCCCC else "other")
    out = world.e.read(out_start, size) if state == "new" and size else b""
    return rig.Run(0, out=out, desc=(size, state), calls=rig.call_names(world.calls))


if __name__ == "__main__":
    sys.exit(rig.cli(FUNC, NAME, Model, cases, MUTATIONS, real_run, setup))
