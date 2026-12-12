# SPDX-License-Identifier: GPL-3.0-or-later
"""Src/SubTile.cpp's three-byte pixel decoder: FUN_0060d6f0.

Run: cd tools/emu && .venv/bin/python subtile_pixels_decode.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0060d6f0

`FUN_0060d6f0` (200 bytes, 0x60d6f0..0x60d7b7) turns a block of three-byte
pixels into one byte each: the key pixel becomes 0, every other goes through
the callback.  Four stack words (`ret 0x10`): the pixels, their byte count, the
key's three bytes and the callback.

    0060d6f4  MOV EAX,0x55555556 / IMUL [EBP + 0xc]   ; the count divided by 3
    0060d713  CALL 0x40b380                            ; the bytes, line 0xd8
    0060d744  CALL 0x681ef0                            ; zeroed
    0060d760  MOV AL,[ESI - 1] / CMP AL,CL             ; the pixel's three bytes
    0060d76a  CMP [ESI],CH / JNE 0x60d77a              ;   against the key's
    0060d771  CMP [ESI + 1],CL' / JNE 0x60d77a
    0060d776  XOR AL,AL                                ; the key answers 0
    0060d784  CALL [EBP + 0x14]                        ; else the callback
    0060d787  TEST AL,AL / JE fatal (line 0xe4)        ; a zero answer is fatal
    0060d78d  ADD EBX,1 / ADD ESI,3

The callback is called with the three bytes as dwords and pops them (`ret
0xc`): no caller adjusts the stack.  Only the low byte of its answer is stored.
The answer is the new buffer, `count / 3` bytes; `FUN_0060d5b0` runs the same
loop into a descriptor instead.
"""
import sys

import _codec_rig as rig

FUNC = 0x60D6F0
NAME = "subtile_pixels_decode"

MUTATIONS = (
    "count_not_divided",
    "count_rounded_up",
    "key_low_byte_only",
    "key_ignored",
    "key_inverted",
    "stride_two",
    "stride_four",
    "answer_all_zero",
    "store_first_byte",
    "store_key_as_one",
    "no_memset",
    "answer_plus_one",
    "callback_order",
)


class Model:
    """The key pixel becomes 0, every other takes the callback's low byte."""

    def __init__(self):
        self.defect = None

    def run(self, case):
        return self.body(case)

    def body(self, case):
        count = len(case.pixels) // 3
        if self.defect == "count_rounded_up":
            count = -(-len(case.pixels) // 3)
        if self.defect == "count_not_divided":
            count = len(case.pixels)
        stride = 3
        if self.defect == "stride_two":
            stride = 2
        if self.defect == "stride_four":
            stride = 4
        key = (case.key & 0xFF, (case.key >> 8) & 0xFF, (case.key >> 16) & 0xFF)
        out = bytearray(b"\x00" * count)
        for index in range(count):
            pixel = case.pixels[index * stride:index * stride + 3]
            pixel = pixel + b"\x00" * (3 - len(pixel))
            first, second, third = pixel[0], pixel[1], pixel[2]
            if self.defect == "key_low_byte_only":
                keyed = first == key[0]
            elif self.defect == "key_ignored":
                keyed = False
            elif self.defect == "key_inverted":
                keyed = not (first == key[0] and second == key[1] and third == key[2])
            else:
                keyed = first == key[0] and second == key[1] and third == key[2]
            if keyed:
                value = 1 if self.defect in ("key_inverted", "store_key_as_one") or self.defect == "store_key_as_one" else 0
                if self.defect == "key_inverted":
                    value = 0
                out[index] = 0 if self.defect not in ("store_key_as_one",) else 1
            else:
                if self.defect == "answer_all_zero":
                    value = 0
                elif self.defect == "callback_order":
                    value = (first + 3 * second + third) | 1
                elif self.defect == "store_first_byte":
                    value = first | 1
                else:
                    value = (3 * first + second + third) | 1
                out[index] = value & 0xFF
        if self.defect == "no_memset" and not count:
            out = bytearray(b"\xCC")
        answer = 0
        if self.defect == "answer_plus_one":
            answer = 1
        calls = (("ALLOC", count),)
        return rig.Run(answer, out=bytes(out), calls=calls)


def shapes():
    """(label, pixels, key) triples that put the key and the callback to work."""
    return [
        ("one literal pixel", b"\x10\x20\x30", 0x00),
        ("one key pixel", b"\x0A\x0B\x0C", 0x0C0B0A),
        ("key then literal", b"\x01\x02\x03\x04\x05\x06", 0x030201),
        ("literal then key", b"\x04\x05\x06\x01\x02\x03", 0x030201),
        ("two literals", b"\x10\x20\x30\x40\x50\x60", 0xFF),
        ("two key pixels", b"\x01\x02\x03\x01\x02\x03", 0x030201),
        ("two bytes short of a pixel", b"\x01\x02", 0x00),
        ("one byte short of a pixel", b"\x01\x02\x03\x04", 0x00),
        ("no pixels", b"", 0x00),
        ("key 0xffffff", b"\xFF\xFF\xFF\x00\x00\x00", 0xFFFFFF),
        ("a key that differs in the third byte", b"\x01\x02\x03", 0x040302),
        ("a key that differs in the first byte", b"\x01\x02\x03", 0x030200),
        ("sixteen pixels", bytes(range(0x30)), 0xFFFF00),
        ("literals over 0x80", bytes([0x81, 0x82, 0x83, 0x7F, 0x80, 0x81]), 0x00),
    ]


def cases(count):
    shapes_ = shapes()
    out = []
    for index in range(max(count, len(shapes_))):
        label, pixels, key = shapes_[index % len(shapes_)]
        out.append(rig.Case(label=label, pixels=pixels, key=key, answers={"BLOCKS": 1}))
    return out


def setup(world, case):
    """The pixels in the first block; the allocator hands out the second, so the
    `memset` of the buffer cannot reach them."""
    block = world.blocks[0]
    world.e.mu.mem_write(block, case.pixels)
    case.blocks = [world.blocks[1]]
    return block


def real_run(world, func, case, pixel_block):
    """Run game.exe's decoder and read back the buffer it answers."""
    eax = world.e.call(func, pixel_block, len(case.pixels), case.key, world.callback)
    count = len(case.pixels) // 3
    out = world.e.read(eax, count) if count else b""
    return rig.Run(0, out=out, calls=rig.call_names(world.calls))


if __name__ == "__main__":
    sys.exit(rig.cli(FUNC, NAME, Model, cases, MUTATIONS, real_run, setup))
