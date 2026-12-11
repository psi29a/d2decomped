# SPDX-License-Identifier: GPL-3.0-or-later
"""Src/SubTile.cpp's in-place subtile re-encoder: FUN_0060db20.

Run: cd tools/emu && .venv/bin/python subtile_reencode_self.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0060db20

`FUN_0060db20` (57 bytes, 0x60db20..0x60db58) rewrites a subtile descriptor's
own block in the form the block asks for: the grid when the isometric window has
no hole, the run-length form when it has one.  The descriptor arrives in ECX,
there is no stack word and no answer.

    0060db22  MOV EDI,ECX / MOV ESI,[EDI + 0x10]   ; the 0x200-byte block
    0060db29  CALL 0x0060d7e0                      ; a hole in the window?
    0060db35  CALL 0x0060d840                      ;   the run-length form, into EDI
    0060db3e  CALL 0x0060d9c0                      ;   else the grid form
    0060db45  CALL 0x40b3c0                        ; the 0x200 block is freed, line 0x1de

The descriptor keeps its first dwords; the helper it calls replaces the size and
the data pointer.  `FUN_0060a650` runs it for a DT1 block of format 0x2000.
"""
import struct
import sys

import _codec_rig as rig
import subtile_encode

FUNC = 0x60DB20
NAME = "subtile_reencode_self"

MUTATIONS = (
    "holes_inverted",
    "always_diamond",
    "always_encode",
    "frees_nothing",
    "diamond_size_0x20",
    "encode_flags_one",
)


class Model:
    """A hole in the window picks the run-length form, no hole the grid."""

    def __init__(self):
        self.defect = None

    def run(self, case):
        return self.body(case)

    def body(self, case):
        data = case.buffer
        flags, size = case.desc[2], case.desc[3]
        calls = []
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
            encoded, new_flags, new_size = inner.out, inner.desc[2], inner.desc[3]
            if self.defect == "encode_flags_one":
                new_flags = 1
            calls += [("ALLOC", 0x5AF), ("ALLOC", max(new_size, 1)), ("FREE", "block1")]
        else:
            encoded = rig.diamond(data)
            new_flags = 1
            new_size = 0x20 if self.defect == "diamond_size_0x20" else 0x100
            calls.append(("ALLOC", 0x100))
        if self.defect != "frees_nothing":
            calls.append(("FREE", "old"))
        return rig.Run(0, out=encoded, desc=(case.desc[0], case.desc[1], new_flags, new_size,
                                             case.desc[4], "new"), calls=tuple(calls))


class _Inner:
    """The little case `subtile_encode.Model` reads."""

    def __init__(self, buffer, desc, keys):
        self.buffer = buffer
        self.desc = desc


def shapes():
    """Subtile blocks: the empty one, a solid one, and holes on the window's edges."""
    solid = bytes([0x11]) * 0x200
    holed = bytearray(solid)
    holed[0x0E] = 0
    outside = bytearray(solid)
    outside[0x1FF] = 0
    row7 = bytearray(solid)
    row7[7 * 0x20 + 0x10] = 0
    row14 = bytearray(solid)
    row14[14 * 0x20 + 0x0E] = 0
    return [
        ("all zeros", bytes(0x200)),
        ("all literals", solid),
        ("a hole in row 0's window", bytes(holed)),
        ("a zero outside the window", bytes(outside)),
        ("a hole in row 7", bytes(row7)),
        ("a hole in row 14's window", bytes(row14)),
        ("one literal, the rest zeros", bytes([0x22]) + bytes(0x1FF)),
        ("the last row's first byte zero", bytes([0x33]) * 0x1E0 + bytes([0x00]) + bytes([0x33]) * 0x1F),
    ]


def cases(count):
    shapes_ = shapes()
    out = []
    for index in range(max(count, len(shapes_))):
        label, buffer = shapes_[index % len(shapes_)]
        out.append(rig.Case(label=label, buffer=buffer, desc=(0x1234, 0x5678, 0x0010, 0x200, 0x9ABC),
                            answers={"BLOCKS": 2}))
    return out


def setup(world, case):
    """The descriptor in the first block, its block in the second; the allocator gets the rest."""
    desc, data = world.blocks[0], world.blocks[1]
    world.e.mu.mem_write(desc, struct.pack("<IIHHII", case.desc[0], case.desc[1], case.desc[2],
                                           case.desc[3], case.desc[4], data))
    world.e.mu.mem_write(data, case.buffer)
    case.blocks = [world.blocks[2], world.blocks[3]]
    return desc


def real_run(world, func, case, context):
    """Run game.exe's body and read the descriptor back."""
    desc = context
    world.e.call(func, ecx=desc)
    raw = world.e.read(desc, 0x14)
    first, second = struct.unpack("<II", raw[:8])
    flags, size = struct.unpack("<HH", raw[8:12])
    third = struct.unpack("<I", raw[0xC:0x10])[0]
    data = struct.unpack("<I", raw[0x10:0x14])[0]
    out = world.e.read(data, size) if size else b""
    return rig.Run(0, out=out, desc=(first, second, flags, size, third, "new"),
                   calls=rig.call_names(world.calls, {world.blocks[1]: "old"}))


if __name__ == "__main__":
    sys.exit(rig.cli(FUNC, NAME, Model, cases, MUTATIONS, real_run, setup))
