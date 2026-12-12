# SPDX-License-Identifier: GPL-3.0-or-later
"""Src/SubTile.cpp's descriptor pixel decoder: FUN_0060d5b0.

Run: cd tools/emu && .venv/bin/python subtile_descriptor_decode.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0060d5b0

`FUN_0060d5b0` (306 bytes, 0x60d5b0..0x60d6e1) is `FUN_0060d6f0`'s loop into a
descriptor instead of a bare buffer: ECX the destination descriptor, EDX the
source, the key and the callback on the stack (`ret 8`).

    0060d5f7  four dwords copied from the source descriptor
    0060d60d  AND word [ESI + 8],0xfffe      ; bit 0 goes, the rest stays
    0060d616  [ESI + 0x10] = 0 / word [ESI + 0xa] = 0
    0060d61e  MOVZX EDX,word [EDI + 0xa] / IMUL 0x55555556
    0060d62c  the size divided by 3, asserted non-zero (line 0x8e) and
              below 0x10000 (line 0x8f)
    0060d651  CALL 0x40b380                  ; line 0x90, asserted (0x91)
    0060d66b  CALL 0x681ef0                  ; zeroed
    0060d670  OR word [ESI + 8],1            ; ours
    0060d67a  word [ESI + 0xa] = BX          ; the byte count
    0060d690  the same key-and-callback loop as `FUN_0060d6f0`

The size comes from the source descriptor's `+0xa` word, so a source whose size
is not a multiple of three loses the remainder.  The callback's first argument
carries the destination pointer above its low byte: the body pushes EAX without
masking it, which a port does not have to reproduce.
"""
import struct
import sys

import _codec_rig as rig

FUNC = 0x60D5B0
NAME = "subtile_descriptor_decode"

MUTATIONS = (
    "size_not_divided",
    "size_rounded_up",
    "key_low_byte_only",
    "key_ignored",
    "flags_not_set",
    "size_left_zero",
    "copy_two_dwords",
    "copy_no_dwords",
    "answer_plus_one",
    "store_first_byte",
    "data_not_stored",
)


class Model:
    """The source's size over three bytes become one byte each in a new buffer."""

    def __init__(self):
        self.defect = None

    def run(self, case):
        return self.body(case)

    def body(self, case):
        d0, d1, flags, size = case.desc[0], case.desc[1], case.desc[2], case.desc[3]
        source = case.buffer
        if self.defect == "size_not_divided":
            count = size
        elif self.defect == "size_rounded_up":
            count = -(-size // 3)
        else:
            count = size // 3
        key = (case.key & 0xFF, (case.key >> 8) & 0xFF, (case.key >> 16) & 0xFF)
        out = bytearray(count)
        for index in range(count):
            pixel = source[index * 3:index * 3 + 3]
            pixel = pixel + b"\x00" * (3 - len(pixel))
            first, second, third = pixel
            if self.defect == "key_low_byte_only":
                keyed = first == key[0]
            elif self.defect == "key_ignored":
                keyed = False
            else:
                keyed = first == key[0] and second == key[1] and third == key[2]
            if keyed:
                out[index] = 0
            elif self.defect == "store_first_byte":
                out[index] = first | 1
            else:
                out[index] = ((3 * first + second + third) | 1) & 0xFF
        new_flags = (flags & 0xFFFE) | (0 if self.defect == "flags_not_set" else 1)
        new_size = 0 if self.defect == "size_left_zero" else count
        copied = (d0, d1)
        if self.defect == "copy_two_dwords":
            copied = (d0, 0)
        if self.defect == "copy_no_dwords":
            copied = (0, 0)
        answer = 1 if self.defect == "answer_plus_one" else 0
        data = b"" if self.defect == "data_not_stored" else bytes(out)
        return rig.Run(answer, out=data, desc=(copied[0], copied[1], new_flags, new_size),
                       calls=(("ALLOC", count),))


def shapes():
    """(label, pixels, key, size, flags) — sizes from 3 to 0x60, key hits and misses."""
    return [
        ("one literal", b"\x10\x20\x30", 0x00, 3, 0x0000),
        ("one key", b"\x0A\x0B\x0C", 0x0C0B0A, 3, 0x0005),
        ("two pixels, key then literal", b"\x01\x02\x03\x04\x05\x06", 0x030201, 6, 0x0007),
        ("three pixels", b"\x11\x12\x13\x14\x15\x16\x17\x18\x19", 0xFFFF, 9, 0x0001),
        ("size one over a multiple", b"\x11\x12\x13\x14\x15\x16\x17", 0x00, 7, 0x0001),
        ("size two over a multiple", b"\x11\x12\x13\x14\x15\x16\x17\x18", 0x00, 8, 0x0001),
        ("flags with bit 0 set", b"\x01\x01\x01", 0x00, 3, 0x0001),
        ("flags with every bit", b"\x01\x01\x01", 0x00, 3, 0xFFFF),
        ("0x20 pixels", bytes(range(0x60)), 0x050403, 0x60, 0x0010),
        ("0x40 pixels, key 0xffffff", b"\xFF\xFF\xFF" * 0x40, 0xFFFFFF, 0xC0, 0x0020),
        ("pixels over 0x80", bytes([0x81, 0x82, 0x83] * 4), 0x00, 12, 0x0003),
        ("a key that misses by one byte", b"\x01\x02\x03", 0x040302, 3, 0x0000),
        ("first byte matches the key only", b"\x01\x09\x09", 0x030201, 3, 0x0000),
        ("first two bytes match the key only", b"\x01\x02\x09", 0x030201, 3, 0x0000),
        ("the key at the first of two pixels", b"\x01\x02\x03\x09\x08\x07", 0x030201, 6, 0x0000),
    ]


def cases(count):
    shapes_ = shapes()
    out = []
    for index in range(max(count, len(shapes_))):
        label, pixels, key, size, flags = shapes_[index % len(shapes_)]
        out.append(rig.Case(label=label, buffer=pixels, key=key, size=size,
                            desc=(0x1234, 0x5678, flags, size),
                            answers={"BLOCKS": 1}))
    return out


def setup(world, case):
    """The source descriptor and its data; the destination and the buffer come from the other blocks."""
    source, data = world.blocks[0], world.blocks[1]
    d0, d1, flags, size = case.desc[0], case.desc[1], case.desc[2], case.desc[3]
    world.e.mu.mem_write(source, struct.pack("<IIHHII", d0, d1, flags, size, 0x9ABC, data))
    world.e.mu.mem_write(data, case.buffer)
    case.blocks = [world.blocks[3]]
    return source, world.blocks[2]


def real_run(world, func, case, context):
    """Run game.exe's body, then read the destination descriptor and its new buffer."""
    source, dest = context
    world.e.call(func, case.key, world.callback, ecx=dest, edx=source)
    dwords = world.e.read(dest, 0x14)
    first, second = rig.r32(dwords, 0), rig.r32(dwords, 4)
    flags, size = rig.r16(dwords, 8), rig.r16(dwords, 0xA)
    data = rig.r32(dwords, 0x10)
    out = world.e.read(data, size) if size else b""
    return rig.Run(0, out=out, desc=(first, second, flags, size), calls=rig.call_names(world.calls))


if __name__ == "__main__":
    sys.exit(rig.cli(FUNC, NAME, Model, cases, MUTATIONS, real_run, setup))
