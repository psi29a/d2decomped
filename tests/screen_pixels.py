# SPDX-License-Identifier: GPL-3.0-or-later
"""The pixels of d2d's `screenshot` verb (an 8-bit PNG), for the headless tests that ask what's drawn over what."""
import struct
import zlib


def read(path):
    """The picture at `path` as rows of (r, g, b)."""
    with open(path, "rb") as image:
        png = image.read()
    offset, packed = 8, b""
    while offset < len(png):
        length, kind = struct.unpack_from(">I4s", png, offset)
        body = png[offset + 8:offset + 8 + length]
        if kind == b"IHDR":
            width, height, depth, colour = struct.unpack_from(">IIBB", body)
            assert depth == 8 and colour in (2, 6), (depth, colour)
            size = 3 if colour == 2 else 4
        elif kind == b"IDAT":
            packed += body
        offset += 12 + length
    raw, stride, above, rows = zlib.decompress(packed), width * size, bytearray(width * size), []
    for row in range(height):
        start = row * (stride + 1)
        method, line = raw[start], bytearray(raw[start + 1:start + 1 + stride])
        for i in range(stride):                          # PNG's row filters
            left = line[i - size] if i >= size else 0
            corner = above[i - size] if i >= size else 0
            up = above[i]
            if method == 1:
                line[i] = (line[i] + left) & 255
            elif method == 2:
                line[i] = (line[i] + up) & 255
            elif method == 3:
                line[i] = (line[i] + (left + up) // 2) & 255
            elif method == 4:
                guess = left + up - corner
                near = min((abs(guess - left), 0, left), (abs(guess - up), 1, up), (abs(guess - corner), 2, corner))
                line[i] = (line[i] + near[2]) & 255
        above = line
        rows.append([tuple(line[i:i + 3]) for i in range(0, stride, size)])
    return rows


def changed(before, after, box, bright):
    """The share of the pixels of `box` (left, top, right, bottom) at least `bright` in `before` that differ in `after`."""
    left, top, right, bottom = box
    lit = [(x, y) for y in range(top, bottom) for x in range(left, right) if max(before[y][x]) >= bright]
    assert len(lit) > 20, f"nothing to cover in {box}: {len(lit)} lit pixels"
    return sum(before[y][x] != after[y][x] for x, y in lit) / len(lit)
