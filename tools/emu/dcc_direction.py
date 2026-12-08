# SPDX-License-Identifier: GPL-3.0-or-later
"""Run game.exe 1.14d's DCC direction decoder (FUN_0060bff0, SRC/Codec.cpp) on DCC files and print its frames.

    uv run python dcc_direction.py --exe /path/to/Game.exe [--jobs N] ROOT < paths

Each line of stdin names a DCC file under ROOT. For every direction game.exe decodes, one line a frame:
"<path> <direction> <frame> <width> <height> <x_offset> <y_offset> <fnv1a32 of the pixels, rows top down>",
the format tools/dcc-dump prints for d2d's decoder, so the two diff line by line.

The call is the sprite cache's (FUN_005ff6e0 at 0x5ff71e): __fastcall, ECX the bytes of the direction read
from the file, EDX the pool (0x89db60's value), then on the stack the bytes read, the DCC's header blob
(+0x14 directions, +0x18 frames a direction, +0x1c the dword offset table; FUN_005ff760), the layer record
(its +0xc + direction * 4 get each direction's output offset), the first direction, the count, an out slot
for the output's size and the file name. It returns the output: one cel a frame, each a 0x20-byte header
(+4 width, +8 height, +0xc x offset, +0x10 y offset, +0x14 the optional bytes, +0x1c the RLE's length)
then the frame's rows packed by FUN_0060bdb0 (bottom row first, 0x80 ends a row, 0x80 | n skips n, n
copies n), the next 0x23 + [+0x1c] + [+0x14] bytes on (FUN_005fec90's walk).

Hooked: FUN_0040b430 (the pool allocator: a fresh block of EDX bytes) and FUN_00410610 (the log, reached
only on a decompression error: the file is reported). Everything else runs for real.

The pixel buffer is the global at 0x90d8a8, 0x40000 bytes: 65536 four-byte entries, the cell table at
0x94d8a8 right after it. A direction that needs more entries makes FUN_0060b9a0 write on into the cell
table (game.exe has no check) and then follow what it wrote. Such a direction is reported as
"<path> <direction> overrun" instead of its frames, and the decoder starts afresh.
"""
import argparse
import multiprocessing
import struct
import sys
from pathlib import Path

from unicorn import UC_HOOK_MEM_WRITE
from unicorn.x86_const import UC_X86_REG_EDX, UC_X86_REG_EIP

import emu

CALL_LIMIT = 400_000_000
DECODER = 0x60BFF0
ALLOC = 0x40B430
LOG = 0x410610
PIXEL_BUFFER_END = 0x94D8A8                     # 0x90d8a8 + 0x40000: the cell table starts here
CELL_TABLE_END = 0x969020                       # the frame records
FILL = (0x60B9A0, 0x60BDB0)                     # FUN_0060b9a0, which fills the pixel buffer


class DecodeError(Exception):
    pass


class Overrun(Exception):
    pass


def fnv1a(pixels):
    value = 0x811C9DC5
    for pixel in pixels:
        value = ((value ^ pixel) * 0x01000193) & 0xFFFFFFFF
    return value


def unpack_cel(width, height, rle):
    """FUN_0060bdb0's packing undone: rows bottom up, top-down pixels out."""
    rows = [bytearray(width) for _ in range(height)]
    row, column, at = height - 1, 0, 0
    while row >= 0 and at < len(rle):
        code = rle[at]
        at += 1
        if code == 0x80:
            row, column = row - 1, 0
        elif code & 0x80:
            column += code & 0x7F
        else:
            rows[row][column:column + code] = rle[at:at + code]
            at += code
            column += code
    return b"".join(rows)


class Decoder:
    def __init__(self, exe):
        self.engine = emu.Emu(exe)
        self.engine.hook(ALLOC, lambda machine: machine.alloc(machine.mu.reg_read(UC_X86_REG_EDX)), 3)
        self.engine.hook(LOG, self.failed, 0)
        self.engine.mu.hook_add(UC_HOOK_MEM_WRITE, self.wrote, begin=PIXEL_BUFFER_END, end=CELL_TABLE_END - 1)
        self.mark = self.engine.brk
        self.overrun = False

    def wrote(self, unicorn, access, address, size, value, user):
        """A byte FUN_0060b9a0 stores past the pixel buffer: a pixel entry over the cell table."""
        if size == 1 and FILL[0] <= unicorn.reg_read(UC_X86_REG_EIP) < FILL[1]:
            self.overrun = True
            unicorn.emu_stop()

    def failed(self, machine):
        raise DecodeError("Sprite Decompression Error")

    def direction(self, data, direction):
        engine = self.engine
        engine.brk = self.mark
        if len(data) < 15 or len(data) < 15 + 4 * data[2]:
            raise DecodeError("truncated header")
        directions, per_direction = data[2], struct.unpack_from("<I", data, 3)[0]
        offsets = list(struct.unpack_from(f"<{directions}I", data, 15)) + [len(data)]
        header = engine.alloc(0x1C + 4 * (directions + 1))
        engine.w32(header + 0x14, directions)
        engine.w32(header + 0x18, per_direction)
        for index, offset in enumerate(offsets):
            engine.w32(header + 0x1C + 4 * index, offset)
        chunk = data[offsets[direction]:offsets[direction + 1]]
        source = engine.alloc(len(chunk) + 16)
        engine.mu.mem_write(source, chunk)
        record = engine.alloc(0x100)
        size_out = engine.alloc(4)
        name = engine.alloc(16)
        self.overrun = False
        out = engine.call(DECODER, len(chunk), header, record, direction, 1, size_out, name, ecx=source, edx=0, limit=CALL_LIMIT)
        if self.overrun:
            raise Overrun()
        frames = []
        at = out
        for _ in range(per_direction):
            cel = struct.unpack("<8i", engine.read(at, 0x20))
            width, height, x_offset, y_offset, optional, length = cel[1], cel[2], cel[3], cel[4], cel[5], cel[7]
            pixels = unpack_cel(width, height, engine.read(at + 0x20, length))
            frames.append((width, height, x_offset, y_offset, fnv1a(pixels)))
            at += 0x23 + length + optional
        return frames


_decoder = None


def work(job):
    global _decoder
    exe, root, path = job
    data = (Path(root) / path).read_bytes()
    lines = []
    if len(data) < 3:
        return f"{path} error truncated header"
    for direction in range(data[2]):
        if _decoder is None:
            _decoder = Decoder(exe)
        try:
            frames = _decoder.direction(data, direction)
        except DecodeError as error:
            lines.append(f"{path} error {error}")
            break
        except Overrun:
            lines.append(f"{path} {direction} overrun")
            _decoder = None                         # its globals are trampled: start afresh
            continue
        except RuntimeError as error:               # emu's own fault: reported, never compared
            lines.append(f"{path} {direction} fault {str(error).split(';')[0]}")
            _decoder = None
            continue
        for index, frame in enumerate(frames):
            lines.append(f"{path} {direction} {index} {frame[0]} {frame[1]} {frame[2]} {frame[3]} {frame[4]:08x}")
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe")
    parser.add_argument("--jobs", type=int, default=1)
    parser.add_argument("root")
    args = parser.parse_args()
    paths = [line.strip() for line in sys.stdin if line.strip()]
    jobs = [(args.exe, args.root, path) for path in paths]
    if args.jobs > 1:
        with multiprocessing.Pool(args.jobs) as pool:
            for text in pool.imap(work, jobs, chunksize=8):
                if text:
                    print(text)
    else:
        for job in jobs:
            text = work(job)
            if text:
                print(text)


if __name__ == "__main__":
    main()
