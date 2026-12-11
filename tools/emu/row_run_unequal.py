# SPDX-License-Identifier: GPL-3.0-or-later
"""The unequal-run scan beside Src/SubTile.cpp's encoders: FUN_0060d3a0.

Run: cd tools/emu && .venv/bin/python row_run_unequal.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0060d3a0

`FUN_0060d3a0` (143 bytes, 0x60d3a0..0x60d42e) counts the run of bytes that
differ from its argument, then skips the run that follows.  ECX the start, EDX
the end, four stack words: the byte, the cap, then the two dwords it writes.
The assert on line 0x6f (`DAT_0x6cc837`) fires when the start is not below the end.

    0060d3c3  MOV AL,[EBP + 8]          ; the byte the run avoids
    0060d3d0  CMP [ECX],AL / JE done    ; while the bytes differ
    0060d3d4  CMP ESI,EDI / JGE done    ;   and the cap is not reached
    0060d3d8  ADD ECX,1 / ADD ESI,1
    0060d3e2  CMP ECX,EDX / JNE 0x60d400
    0060d3e6  [first] = 1 / [second] = 0     ; the literals ran to the end
    0060d400  [first] = 0
    0060d410  CMP [ECX],AL / JNE ...         ; skip the run of the byte
    0060d422  [second] = (ECX == EDX)

The row encoder `FUN_0060d840` calls this one with a zero byte to measure a
row's non-zero literals and learn whether the zeros after them close the row.
`0x60d280` counts the opposite run, and `0x60d310` counts this one's way with
the byte in CL.
"""
import sys

import _codec_rig as rig

FUNC = 0x60D3A0
NAME = "row_run_unequal"

MUTATIONS = (
    "count_equal_run",
    "max_ignored",
    "max_off_by_one",
    "no_skip",
    "skip_from_start",
    "skip_one_byte",
    "flags_swapped",
    "second_inverted",
    "first_always",
    "answer_zero",
    "answer_plus_one",
    "byte_from_pointer",
    "count_after_skip",
)


class Model:
    """Count the bytes that avoid the argument, then skip the run of it."""

    def __init__(self):
        self.defect = None

    def run(self, case):
        return self.body(case)

    def body(self, case):
        data, end = case.buffer, len(case.buffer)
        byte = data[0] if self.defect == "byte_from_pointer" else case.byte & 0xFF
        limit = end if self.defect == "max_ignored" else case.max
        index, count = 0, 0
        differs = (lambda b: b == byte) if self.defect == "count_equal_run" else (lambda b: b != byte)
        while index < end and differs(data[index]):
            if self.defect == "max_off_by_one":
                if count > limit:
                    break
            elif self.defect != "max_ignored" and count >= limit:
                break
            index, count = index + 1, count + 1
        if index == end:
            first, second = 1, 0
        else:
            first = 0
            if self.defect == "skip_one_byte":
                if index < end and data[index] == byte:
                    index += 1
            elif self.defect != "no_skip":
                if self.defect == "skip_from_start" and index > 0:
                    index -= 1
                while index < end and data[index] == byte:
                    index += 1
            second = 1 if index == end else 0
        if self.defect == "flags_swapped":
            first, second = second, first
        if self.defect == "second_inverted":
            second = 0 if second else 1
        if self.defect == "count_after_skip":
            count = index
        if self.defect == "first_always":
            first = 1
        answer = count
        if self.defect == "answer_zero":
            answer = 0
        if self.defect == "answer_plus_one":
            answer = count + 1
        return rig.Run(answer, desc=(first, second))


def runs():
    """The (label, buffer, byte, cap) shapes the scan has to get right."""
    return [
        ("literals then zeros", b"\x11\x22\x33\x00\x00\x00", 0x00, 0x7F),
        ("literals to the end", b"\x11\x22\x33", 0x00, 0x7F),
        ("zeros from the start", b"\x00\x00\x11", 0x00, 0x7F),
        ("every byte the argument", b"\x00\x00\x00\x00", 0x00, 0x7F),
        ("one literal", b"\x44\x00", 0x00, 0x7F),
        ("one literal to the end", b"\x44", 0x00, 0x7F),
        ("cap 0, literals first", b"\x11\x22\x00", 0x00, 0),
        ("cap below the literals", b"\x11\x22\x33\x44\x00", 0x00, 2),
        ("cap at the literals", b"\x11\x22\x33\x00", 0x00, 3),
        ("a non-zero argument", b"\x00\x11\x00\x11\x11\x22", 0x11, 0x7F),
        ("byte 0xff", b"\x01\xFF\x02\xFF", 0xFF, 0x7F),
        ("literals then zeros to the end", b"\x05\x06\x00\x00", 0x00, 0x7F),
        ("max 0x7f on sixty-four literals", bytes(range(1, 0x41)), 0x00, 0x7F),
        ("cap 6 on sixty-four literals", bytes(range(1, 0x41)), 0x00, 6),
        ("alternating", b"\x00\x01\x00\x01", 0x00, 0x7F),
    ]


def cases(count):
    shapes = runs()
    out = []
    for index in range(max(count, len(shapes))):
        label, buffer, byte, cap = shapes[index % len(shapes)]
        out.append(rig.Case(label=label, buffer=buffer, byte=byte, max=cap, answers={"BLOCKS": 1}))
    return out


def setup(world, case):
    """The bytes the scan reads, and the two flag words."""
    block = world.blocks[0]
    world.e.mu.mem_write(block, case.buffer)
    return block, world.blocks[1]


def real_run(world, func, case, context):
    """Run game.exe's body on the case's range."""
    start, flags = context
    end = start + len(case.buffer)
    eax = world.e.call(func, case.byte, case.max, flags, flags + 4, ecx=start, edx=end)
    return rig.Run(eax, desc=(world.e.r32(flags), world.e.r32(flags + 4)), calls=world.calls)


if __name__ == "__main__":
    sys.exit(rig.cli(FUNC, NAME, Model, cases, MUTATIONS, real_run, setup))
