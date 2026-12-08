# SPDX-License-Identifier: GPL-3.0-or-later
"""Write DCC variants no shipped file has, for dcc_direction.py and tools/dcc-dump to decode side by side.

    uv run python dcc_variants.py SOURCE.dcc OUTDIR

From SOURCE's first direction, as one-direction files: `plain` (unchanged), `optional` (frame i carries
i % 3 + 1 optional bytes: the optional-bytes field widened to 8 bits), `bottomup` (odd frames flagged
bottom-up, their y offset less their height, so each frame's box and the cells stay put: FUN_0060b530
and FUN_0060b2b0 put a bottom-up frame's top at y, a top-down one's at y - height) and `both`. The direction's streams after the frame headers are copied bit for bit; with
optional bytes they follow the headers from the next byte, then the bytes (FUN_0060bff0: the position
rounded up to a byte, each frame's bytes in turn), and the direction's output size grows by them.
A frame's coded-bytes field must be the length FUN_0060bdb0 packs (0x60beed compares them), and a
bottom-up frame packs another region, so each variant is decoded once with that comparison forced
equal to measure the lengths, then written with them. dcc_direction.py decodes the result unchanged.
"""
import struct
import sys
from pathlib import Path

from unicorn import UC_HOOK_CODE
from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_EBP, UC_X86_REG_EDI

import dcc_direction

PACKED_CHECK = 0x60BEED                                 # CMP EDI, EAX: the packed end against the header's

WIDTHS = [0, 1, 2, 4, 6, 8, 10, 12, 14, 16, 20, 24, 26, 28, 30, 32]


class Reader:
    def __init__(self, data, pos=0):
        self.data, self.pos = data, pos

    def get(self, count):
        value = 0
        for index in range(count):
            value |= (self.data[self.pos >> 3] >> (self.pos & 7) & 1) << index
            self.pos += 1
        return value


class Writer:
    def __init__(self):
        self.bits = []

    def put(self, value, count):
        self.bits.extend((value >> index) & 1 for index in range(count))

    def align(self):
        while len(self.bits) % 8:
            self.bits.append(0)

    def bytes(self):
        self.align()
        return bytes(sum(self.bits[at + index] << index for index in range(8)) for at in range(0, len(self.bits), 8))


def signed(value, width):
    """FUN_0060bff0's sign extension (0x6e5fac's bit, 0x6e60b8's fill)."""
    return value - (1 << width) if width and value >> (width - 1) & 1 else value


def variant(data, optional, bottom_up, coded=None):
    if len(data) < 23 or data[0] != 0x74:
        raise ValueError("not a DCC")
    per_direction = struct.unpack_from("<I", data, 3)[0]
    first, second = struct.unpack_from("<I", data, 15)[0], (struct.unpack_from("<I", data, 19)[0] if data[2] > 1 else len(data))
    chunk = data[first:second]
    reader = Reader(chunk)
    out_size = reader.get(32)
    flags = reader.get(2)
    codes = [reader.get(4) for _ in range(7)]
    widths = [WIDTHS[code] for code in codes]
    frames = [[reader.get(width) for width in widths] + [reader.get(1)] for _ in range(per_direction)]
    rest = Reader(chunk, reader.pos)
    rest_bits = len(chunk) * 8 - reader.pos
    extra = [index % 3 + 1 if optional else 0 for index in range(per_direction)]
    if optional:
        codes[5] = 5                                    # 8 bits
    if coded:
        codes[6] = 12                                   # 26 bits: room for any length
    if bottom_up:
        codes[4] = 9                                    # 16 bits: room for y - height
    writer = Writer()
    writer.put(out_size + sum(extra), 32)
    writer.put(flags, 2)
    for code in codes:
        writer.put(code, 4)
    for index, frame in enumerate(frames):
        fields = frame[:7]
        fields[5] = extra[index]
        if coded:
            fields[6] = coded[index]
        flipped = bottom_up and index % 2
        fields[4] = signed(fields[4], widths[4]) - (fields[2] if flipped else 0)
        for value, code in zip(fields, codes):
            writer.put(value & ((1 << WIDTHS[code]) - 1), WIDTHS[code])
        writer.put(1 if flipped else frame[7], 1)
    if sum(extra):
        writer.align()
        for index, count in enumerate(extra):
            for byte in range(count):
                writer.put((index * 16 + byte) & 0xFF, 8)
    for _ in range(rest_bits):
        writer.bits.append(rest.get(1))
    body = writer.bytes()
    header = bytes([0x74, data[1], 1]) + struct.pack("<III", per_direction, 1, 0) + struct.pack("<I", 19)
    return header + body


def packed_lengths(decoder, data):
    """Each frame's packed length, the decoder run with 0x60beed's comparison forced equal."""
    lengths = []

    def measure(unicorn, address, size, user):
        end = unicorn.reg_read(UC_X86_REG_EDI)
        cel = decoder.engine.r32(unicorn.reg_read(UC_X86_REG_EBP) - 0x14)
        lengths.append(end - (cel + 0x20))
        unicorn.reg_write(UC_X86_REG_EAX, end)

    handle = decoder.engine.mu.hook_add(UC_HOOK_CODE, measure, begin=PACKED_CHECK, end=PACKED_CHECK)
    try:
        decoder.direction(data, 0)
    finally:
        decoder.engine.mu.hook_del(handle)
    return lengths


def main():
    source, out = Path(sys.argv[1]), Path(sys.argv[2])
    out.mkdir(parents=True, exist_ok=True)
    data = source.read_bytes()
    decoder = dcc_direction.Decoder(None)
    for name, optional, bottom_up in (("plain", False, False), ("optional", True, False), ("bottomup", False, True), ("both", True, True)):
        draft = variant(data, optional, bottom_up)
        (out / f"{source.stem}_{name}.dcc").write_bytes(variant(data, optional, bottom_up, packed_lengths(decoder, draft)))


if __name__ == "__main__":
    main()
