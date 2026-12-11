# SPDX-License-Identifier: GPL-3.0-or-later
"""Src/SubTile.cpp's pixel block re-encoder: FUN_0060da80.

Run: cd tools/emu && .venv/bin/python subtile_reencode.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0060da80

`FUN_0060da80` (145 bytes, 0x60da80..0x60db10) takes a descriptor whose data is
three bytes a pixel, decodes it to one byte a pixel, and stores the result in
another descriptor as a subtile: the grid form when the block has no hole, the
run-length form when it has one.  EAX the source descriptor, ECX the pixel
callback, EDI the destination, the key on the stack (`ret 4`).

    0060da88  MOVZX ECX,word [EAX + 0xa] / the size
    0060da92  CALL 0x0060d6f0                  ; the decoded bytes, size / 3
    0060daa0  CMP [ECX],0 ... 0x200 times      ; every byte zero?
    0060dac0  word [EDI + 8] = 0, +0xa = 0, +0x10 = 0   ; then the descriptor is cleared
    0060dadf  CALL 0x0060d7e0                  ; a hole anywhere in the window?
    0060daeb  CALL 0x0060d840                  ;   the run-length form
    0060daf4  CALL 0x0060d9c0                  ;   else the grid form
    0060db07  CALL 0x40b3c0                    ; the decoded block is freed

The zero scan always reads 0x200 bytes, however small the decoded block is: a
source under 0x600 bytes makes the body read past its own allocation, so the
cases here all use 0x600 or more and the oracle stays inside the block.  The
grid form sets the size to 0x100 and the run-length form to the bytes it wrote;
both replace the descriptor's data pointer and leave its other dwords alone.
"""
import struct
import sys

import _codec_rig as rig
import subtile_encode

FUNC = 0x60DA80
NAME = "subtile_reencode"

MUTATIONS = (
    "size_not_divided",
    "key_low_byte_only",
    "scan_0x100",
    "scan_0x200_all", 
    "holes_inverted",
    "always_diamond",
    "always_encode",
    "flags_not_or",
    "cleared_size_left",
    "cleared_data_left",
    "no_free",
    "diamond_size_0x20",
)


class Model:
    """Decode three-byte pixels; an all-zero block clears, a hole encodes, else the grid."""

    def __init__(self):
        self.defect = None

    def run(self, case):
        return self.body(case)

    def decoded(self, case):
        count = case.desc[3] // 3
        if self.defect == "size_not_divided":
            count = case.desc[3]
        key = (case.key & 0xFF, (case.key >> 8) & 0xFF, (case.key >> 16) & 0xFF)
        out = bytearray(count)
        for index in range(count):
            pixel = case.pixels[index * 3:index * 3 + 3]
            pixel = pixel + b"\x00" * (3 - len(pixel))
            first, second, third = pixel
            if self.defect == "key_low_byte_only":
                keyed = first == key[0]
            else:
                keyed = first == key[0] and second == key[1] and third == key[2]
            out[index] = 0 if keyed else ((3 * first + second + third) | 1) & 0xFF
        return bytes(out)

    def body(self, case):
        data = self.decoded(case)
        calls = [("ALLOC", len(data))]
        scan = 0x100 if self.defect == "scan_0x100" else 0x200
        empty = not any(data[:scan]) if self.defect != "scan_0x200_all" else not any(data)
        flags, size = case.dest[2], case.dest[3]
        if empty:
            word8 = 0
            size = 0 if self.defect != "cleared_size_left" else size
            calls.append(("FREE", "block0"))
            pointer = "left" if self.defect == "cleared_data_left" else "zero"
            return rig.Run(0, out=b"", desc=(case.dest[0], case.dest[1], word8, size, case.dest[4], pointer),
                           calls=tuple(calls))
        holed = rig.has_holes(data)
        if self.defect == "holes_inverted":
            holed = 0 if holed else 1
        if self.defect == "always_diamond":
            holed = 0
        if self.defect == "always_encode":
            holed = 1
        if holed:
            inner = subtile_encode.Model().body(
                _Inner(buffer=data, desc=(0, 0, flags, 0x3333), keys=()))
            encoded = inner.out
            new_flags, new_size = inner.desc[2], inner.desc[3]
            if self.defect == "flags_not_or":
                new_flags = flags
            calls += [("ALLOC", 0x5AF), ("ALLOC", max(new_size, 1)), ("FREE", "block1")]
        else:
            encoded = rig.diamond(data)
            new_flags = 1
            new_size = 0x20 if self.defect == "diamond_size_0x20" else 0x100
            calls.append(("ALLOC", 0x100))
        if self.defect != "no_free":
            calls.append(("FREE", "block0"))
        return rig.Run(0, out=encoded, desc=(case.dest[0], case.dest[1], new_flags, new_size,
                                             case.dest[4], "new"), calls=tuple(calls))


class _Inner:
    """The little case `subtile_encode.Model` reads."""

    def __init__(self, buffer, desc, keys):
        self.buffer = buffer
        self.desc = desc


def shapes():
    """Pixel blocks: all key, all literal, and one key pixel in each corner of the window."""
    key = 0x000000
    solid = bytes([0x10, 0x20, 0x30]) * 0x200
    one = bytearray(solid)
    for offset in (0x00, 0x02, 0x1FE):
        one[offset * 3:offset * 3 + 3] = b"\x00\x00\x00"
    edge = bytearray(solid)
    edge[0x0E * 3:0x0E * 3 + 3] = b"\x00\x00\x00"
    outside = bytearray(solid)
    outside[0x1F0 * 3:0x1F0 * 3 + 3] = b"\x00\x00\x00"
    first_half = bytes(0x100 * 3) + solid[0x100 * 3:]
    last_literal = bytes(0x200 * 3) + bytes([0x09, 0x08, 0x07])
    near_key = bytes([0x01, 0x02, 0x09]) * 0x200
    return [
        ("every pixel the key", bytes(0x600), key, 0x600),
        ("all literals", solid, key, 0x600),
        ("one key pixel at the start", bytes(one), key, 0x600),
        ("a key pixel in row 0's window", bytes(edge), key, 0x600),
        ("a zero pixel outside the window", bytes(outside), key, 0x600),
        ("all literals, key 0xffffff", solid, 0xFFFFFF, 0x600),
        ("every pixel the key 0x010203", bytes([0x03, 0x02, 0x01]) * 0x200, 0x030201, 0x600),
        ("mixed literals", bytes([0x01, 0x02, 0x03, 0x04, 0x05, 0x06]) * 0x100, 0xFF, 0x600),
        ("a key byte short of the key", near_key, 0x030201, 0x600),
        ("key pixels then literals past 0x100", first_half, key, 0x600),
        ("0x200 key pixels and one literal", last_literal, key, 0x603),
    ]


def cases(count):
    shapes_ = shapes()
    out = []
    for index in range(max(count, len(shapes_))):
        label, pixels, key, size = shapes_[index % len(shapes_)]
        out.append(rig.Case(label=label, pixels=pixels, key=key, desc=(0x1234, 0x5678, 0, size),
                            dest=(0xAAAA, 0xBBBB, 0x0010, 0x7777, 0xCCCC), answers={"BLOCKS": 4}))
    return out


def setup(world, case):
    """The source descriptor and its pixels, the destination descriptor, then the blocks the body asks for."""
    source, pixels, dest = world.blocks[0], world.blocks[1], world.blocks[2]
    world.e.mu.mem_write(source, struct.pack("<IIHHII", case.desc[0], case.desc[1],
                                             0, case.desc[3], 0, pixels))
    world.e.mu.mem_write(pixels, case.pixels)
    world.e.mu.mem_write(dest, struct.pack("<IIHHII", case.dest[0], case.dest[1], case.dest[2],
                                           case.dest[3], case.dest[4], 0xDDDD))
    case.blocks = [world.blocks[3], world.blocks[4], world.blocks[5]]
    return source, dest


def real_run(world, func, case, context):
    """Run game.exe's body and read the destination descriptor and its bytes."""
    source, dest = context
    world.e.call(func, 0, ecx=world.callback, regs={"eax": source, "edi": dest})
    raw = world.e.read(dest, 0x14)
    first, second = struct.unpack("<II", raw[:8])
    flags, size = struct.unpack("<HH", raw[8:12])
    third = struct.unpack("<I", raw[0xC:0x10])[0]
    data = struct.unpack("<I", raw[0x10:0x14])[0]
    state = "zero" if data == 0 else ("left" if data == 0xDDDD else "new")
    out = world.e.read(data, size) if size else b""
    return rig.Run(0, out=out, desc=(first, second, flags, size, third, state),
                   calls=rig.call_names(world.calls))


if __name__ == "__main__":
    sys.exit(rig.cli(FUNC, NAME, Model, cases, MUTATIONS, real_run, setup))
