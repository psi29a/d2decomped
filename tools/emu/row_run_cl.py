# SPDX-License-Identifier: GPL-3.0-or-later
"""The equal-run scan with the byte in CL, beside Src/SubTile.cpp's encoders: FUN_0060d310.

Run: cd tools/emu && .venv/bin/python row_run_cl.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0060d310

`FUN_0060d310` (143 bytes, 0x60d310..0x60d39e) is `FUN_0060d280`'s scan with the
byte in `CL` and the range the other way round: EDX the start, the end on the
stack with the cap and the two flag words.

    0060d314  MOV ESI,[EBP + 8]         ; the end
    0060d317  CMP EDX,ESI / JB ok       ; the assert on line 0x45
    0060d340  CMP CL,[EDX] / JNE done   ; while the bytes match
    0060d344  CMP EAX,EDI / JGE done    ;   and the cap is not reached
    0060d348  ADD EDX,1 / ADD EAX,1
    0060d352  CMP EDX,ESI / JNE 0x60d36e
    0060d356  [first] = 1 / [second] = 0
    0060d36e  [first] = 0
    0060d380  CMP CL,[EDX] / JNE ...    ; skip the rest of the run
    0060d38b  [second] = (EDX == ESI)

Only `CL` is read, so a byte above 0xff arrives truncated.  The subtile encoder
`FUN_0060d840` calls it with `CL` zero to measure a row's leading zeros.
"""
import sys

import _codec_rig as rig

FUNC = 0x60D310
NAME = "row_run_cl"

MUTATIONS = (
    "byte_from_ch",
    "byte_zero",
    "max_ignored",
    "max_off_by_one",
    "no_skip",
    "skip_while_differ",
    "skip_one_byte",
    "flags_swapped",
    "second_inverted",
    "first_always",
    "answer_zero",
    "answer_plus_one",
    "count_after_skip",
    "start_from_second",
)


class Model:
    """Count the run of CL, then skip what the cap left of it."""

    def __init__(self):
        self.defect = None

    def run(self, case):
        return self.body(case)

    def body(self, case):
        data, end = case.buffer, len(case.buffer)
        byte = case.byte & 0xFF
        if self.defect == "byte_from_ch":
            byte = (case.byte >> 8) & 0xFF
        if self.defect == "byte_zero":
            byte = 0
        limit = end if self.defect == "max_ignored" else case.max
        index, count = 0, 0
        if self.defect == "start_from_second" and len(data) > 1:
            index = 1
        while index < end and data[index] == byte:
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
                same = (lambda b: b != byte) if self.defect == "skip_while_differ" else (lambda b: b == byte)
                while index < end and same(data[index]):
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
    """The (label, buffer, byte register, cap) shapes the scan has to get right."""
    return [
        ("leading zeros", b"\x00\x00\x00\x11", 0x00, 0x7F),
        ("zeros to the end", b"\x00\x00", 0x00, 0x7F),
        ("one byte, run to the end", b"\x00", 0x00, 0x7F),
        ("no leading run", b"\x11\x00\x00", 0x00, 0x7F),
        ("a non-zero byte", b"\x11\x11\x22", 0x11, 0x7F),
        ("the byte above 0xff", b"\x34\x34\x35", 0x1234, 0x7F),
        ("the high byte only", b"\x12\x12\x13", 0x1234, 0x7F),
        ("cap 0 on a run", b"\x00\x00\x00", 0x00, 0),
        ("cap below the run", b"\x00\x00\x00\x00", 0x00, 2),
        ("cap at the run", b"\x00\x00\x00\x00", 0x00, 4),
        ("cap 0x7f on 0x7f", bytes(0x7F), 0x00, 0x7F),
        ("cap 0x7f on 0x80", bytes(0x80), 0x00, 0x7F),
        ("byte 0xff", b"\xFF\xFF\x00", 0xFF, 0x7F),
        ("alternating", b"\x01\x02\x01", 0x01, 0x7F),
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
    """Run game.exe's body with the byte in CL and the range in EDX."""
    start, flags = context
    end = start + len(case.buffer)
    eax = world.e.call(func, end, case.max, flags, flags + 4, ecx=case.byte, edx=start)
    return rig.Run(eax, desc=(world.e.r32(flags), world.e.r32(flags + 4)), calls=world.calls)


if __name__ == "__main__":
    sys.exit(rig.cli(FUNC, NAME, Model, cases, MUTATIONS, real_run, setup))
