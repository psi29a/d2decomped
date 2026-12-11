# SPDX-License-Identifier: GPL-3.0-or-later
"""The equal-run scan beside Src/SubTile.cpp's encoders: FUN_0060d280.

Run: cd tools/emu && .venv/bin/python row_run_equal.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0060d280

`FUN_0060d280` (143 bytes, 0x60d280..0x60d30e) counts the run of one byte at the
start of `[ECX, EDX)` and says how it ended.  ECX the start, EDX the end, and
three stack words: the cap, then two dwords it writes.  The assert on line 0x19
(`DAT_0x6cc837`) fires when the start is not below the end.

    0060d2a3  MOV AL,[ECX]              ; the byte whose run this is
    0060d2b0  CMP AL,[ECX] / JNE done   ; while the bytes match
    0060d2b4  CMP ESI,EDI / JGE done    ;   and the cap is not reached
    0060d2b8  ADD ECX,1 / ADD ESI,1     ;   move on
    0060d2c2  CMP ECX,EDX / JNE 0x60d2e0
    0060d2c6  [first] = 1 / [second] = 0    ; the run reached the end
    0060d2e0  [first] = 0
    0060d2f0  CMP AL,[ECX] / JE ...          ; skip the rest of the run
    0060d302  [second] = (ECX == EDX)

So the first flag says "the counted run itself reached the end", the second "the
run, counted and then skipped past the cap, reached the end".  The answer is the
count, capped.  `0x60d3a0` is the same scan for a run of bytes that differ from
its byte argument, and `0x60d310` the same equal-run scan with the byte in CL.
"""
import sys

import _codec_rig as rig

FUNC = 0x60D280
NAME = "row_run_equal"

MUTATIONS = (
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
    "byte_from_second",
    "count_after_skip",
)


class Model:
    """Count the run of the first byte, then skip what the cap left of it."""

    def __init__(self):
        self.defect = None

    def run(self, case):
        return self.body(case)

    def body(self, case):
        data, end = case.buffer, len(case.buffer)
        byte = data[1] if self.defect == "byte_from_second" and len(data) > 1 else data[0]
        limit = end if self.defect == "max_ignored" else case.max
        index, count = 0, 0
        if self.defect == "skip_from_start" and len(data) > 1:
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
    """The (label, buffer, cap, expected count) shapes the scan has to get right."""
    return [
        ("one byte, run to the end", b"\x00", 0x7F),
        ("one byte, cap 0", b"\x00", 0),
        ("three zeros then another byte", b"\x00\x00\x00\x11", 0x7F),
        ("three equal bytes to the end", b"\x22\x22\x22", 0x7F),
        ("cap below the run", b"\x11\x11\x11\x11", 2),
        ("cap at the run", b"\x11\x11\x11\x11", 4),
        ("cap one under the run", b"\x11\x11\x11\x11", 3),
        ("cap 0, two different bytes", b"\x05\x06", 0),
        ("cap 0, three equal bytes", b"\x09\x09\x09", 0),
        ("run of two then two others", b"\x44\x44\x55\x66", 0x7F),
        ("a run that is the whole buffer", bytes([0x7F]) * 0x40, 0x7F),
        ("cap 6 on forty bytes", bytes([0x33]) * 0x40, 6),
        ("a single byte, cap 1", b"\xAA", 1),
        ("alternating, first run one", b"\x01\x02\x01\x02", 0x7F),
        ("max 0x7f of 0x7f", bytes([0x08]) * 0x7F, 0x7F),
        ("max 0x7f of 0x7f and one more", bytes([0x08]) * 0x80, 0x7F),
    ]


def cases(count):
    shapes = runs()
    out = []
    for index in range(max(count, len(shapes))):
        label, buffer, cap = shapes[index % len(shapes)]
        out.append(rig.Case(label=label, buffer=buffer, max=cap, answers={"BLOCKS": 1}))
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
    eax = world.e.call(func, case.max, flags, flags + 4, ecx=start, edx=end)
    return rig.Run(eax, desc=(world.e.r32(flags), world.e.r32(flags + 4)), calls=world.calls)


if __name__ == "__main__":
    sys.exit(rig.cli(FUNC, NAME, Model, cases, MUTATIONS, real_run, setup))
