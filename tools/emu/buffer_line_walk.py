# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_00512a50 on game.exe 1.14d, against a model from its disassembly.

Run: cd tools/emu && .venv/bin/python buffer_line_walk.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00512a50

The reading (Disasm 0x512a50 0x512c20 and DumpBytes 0x512a50 0x512c20 0x1d0,
both 2026-12-08; the record in build/gaps/functions.tsv is 460 bytes with 2
callers and 0 callees):

    00512a50  PUSH EBP                       ; 55
    00512a56  MOV EAX,dword ptr [ECX]        ; 8b 01     the x it walks to
    00512a58  MOV ECX,dword ptr [ECX + 0x4]  ; 8b 49 04  the y it walks to
    00512a5c  MOV EDI,dword ptr [EDX]        ; 8b 3a     the x it starts from
    00512a5e  MOV EDX,dword ptr [EDX + 0x4]  ; 8b 52 04  the y it starts from
    00512a61  SUB EAX,EDI                    ; 2b c7     dx
    00512a63  SUB ECX,EDX                    ; 2b ca     dy
    00512a7a  IMUL EDX,ECX                   ; 0f af d1  dy * dy
    00512a7d  IMUL ESI,EAX                   ; 0f af f0  dx * dx
    00512aa3  IDIV ESI                       ; f7 fe     (dx << 16) / the steps
    00512ab7  IDIV ESI                       ; f7 fe     (dy << 16) / the steps
    00512b57  IMUL EDI,EAX                   ; 0f af f8  row * the width
    00512b5a  ADD EDI,dword ptr [0x007c9154] ; 03 3d ..  the buffer
    00512b66  MOV byte ptr [EDI],AL          ; 88 07     the first pixel
    00512c0b  MOV byte ptr [EDI],DL          ; 88 17     the pixels of the body
    00512c1c  RET 0x4                        ; c2 04 00

`ECX` is the address of the pair the walk goes to, `EDX` the address of the pair
it starts from and the one stack word at `[ebp + 0x8]` is the byte the pixels
get; `RET 0x4` cleans that word, so the argument is on the stack and cleaned by
the callee. The frame is `PUSH EBP` / `MOV EBP,ESP` / `SUB ESP,0x18` with
`PUSH EDI` at 0x512a5b and, on the path that walks, `PUSH EBX` and `PUSH ESI` at
0x512a74; the epilogue pops the three, `MOV ESP,EBP`, `POP EBP`, `RET 0x4`, and
leaves the entry ESP + 8.

`dx` and `dy` are the two deltas as words. When both are 0 the jump at 0x512a6e
reaches `POP EDI` and the epilogue with `EAX` = 0, so nothing is written and
`EBX`, `ESI` and `EDI` keep the words the case brought. Otherwise the walk takes
`d2 = dx * dx + dy * dy` (two `IMUL`s and an `ADD`, the words the machine keeps)
and the step count is the smallest `n >= 1` with `n * n >= d2` signed (the loop
at 0x512a90), stored at `[ebp - 0x18]`; when `d2` is not positive the loop is
skipped, the count is 0 and the `IDIV ESI` at 0x512aa3 takes the #DE, which is
the one case that does not return. Then `step_x = (dx << 16) / n` and
`step_y = (dy << 16) / n` as signed divisions (truncated toward zero, the
remainder in `EDX`), at `[ebp - 0x10]` and `[ebp - 0x14]`, and the walk starts
on the pair `EDX` pointed at: `[ebp - 0x4]` the column, `[ebp - 0x8]` the row,
`[ebp - 0xc]` the counter at 0.

The walk carries two 16.16 accumulators, `EBX` for the column and `ECX` for the
row. Each takes its step and then, when the accumulator holds `0x10000` or more
or `-0x10000` or less (`CMP,0x10000 / JGE`, `CMP,0xffff0000 / JG`), gives the
whole pixels off it: the count is `(acc + (acc < 0 ? 0xffff : 0)) >> 16` read as
a signed word (`CDQ`, `AND EDX,0xffff`, `ADD EAX,EDX`, `SAR EAX,0x10`), the
accumulator loses `count << 16` and the pixel field gains it. The first loop
(0x512ad0) tests the pixel it stands on — `0 <= row < DAT_007c913c` and
`0 <= column < DAT_007c9138`, the width in `EDI` — and when the pixel is inside
it stores the byte of `[ebp + 0x8]` at `DAT_007c9154 + width * row + column`
(0x512b66), keeps that address in `EDI` and goes on into the body; when it is
outside it only takes the steps. The counter ends that loop at the step count.

The body (0x512b80), which runs once a pixel was written, steps both
accumulators, carries `EDI` along with them (`EDI += count` for the column,
`EDI += width * count` for the row), gives up when the column or the row leaves
the buffer, and otherwise stores `DL` — the byte of `[ebp + 0x8]` — at `[EDI]`
(0x512c0b) until the counter reaches `[ebp - 0x18]`. `EAX` at the epilogue is
the row the walk stood on, or the counter on the paths that end there;
`EBX`, `ESI`, `EDI` and `EBP` come back from the pushes.

The two callers are `FUN_00512c20` and `FUN_00512ce0` (`XrefsTo 0x512a50`,
2026-12-08: four `CALL`s each), the two renderer rectangle-outline slots
+0xa8 / +0xac of video-drivers.md, thunked by `renderer_rect_outline` and
`renderer_rect_outline_alt`; each caller chains four of these walks over the
four sides of a rectangle.

The observables of one case: whether the run stopped at the `IDIV` (the fault
site, with the half-written frame, the registers the `SHL` and the `CDQ` left
and the ESP of the three pushes), the pixels in the order the code writes them
(the two plot sites, each with the address and the byte), the `0x34` bytes of
frame from the entry ESP - 0x28 (the three saved registers, the six locals, the
saved `EBP`, the return word and the argument), the `0x400` bytes of the draw
buffer, the point block, the `0x30` bytes of the three globals at `0x7c9130`, a
band under the frame, a band above it and a heap block, then `EAX`, `ECX`,
`EDX`, `EBX`, `ESI`, `EDI`, `EBP`, the ESP the `RET 0x4` leaves and
`EIP == emu.RET_MAGIC`. The fixed cases put each test on both sides of its
bound, inclusive, and cover the two-delta-0 exit, the walk that stays
outside the buffer, the body that leaves it on each of the four sides, a width and a
height of 0, a colour word whose high byte differs and the two deltas whose
squares wrap; the generated cases walk inside the buffer four times in five and
take one of ten edges in the others. `--mutation-check` plants one defect at a
time in the model — the endpoints and the colour (`endpoints_swapped`,
`colour_is_the_high_byte`, `walk_starts_at_the_other_pair`), the step count and
the guard (`squared_length_guard_dropped`, `zero_steps_does_not_fault`,
`steps_off_by_one`, `steps_drop_the_shift`, `steps_are_swapped`,
`d2_is_dx_only`), the tests of the first loop (`row_low_test_dropped`,
`row_high_test_off_by_one`, `column_low_test_dropped`,
`column_high_test_off_by_one`, `steps_test_inverted`), those of the body
(`body_row_low_test_dropped`, `body_row_high_test_dropped`,
`body_column_low_test_dropped`, `body_column_high_test_dropped`), the address
of the pixel (`row_uses_the_height`, `plot_drops_the_base`,
`plot_address_off_by_one`), the stores (`zero_pair_store_dropped`,
`column_store_dropped`, `row_store_dropped`, `step_x_store_dropped`,
`first_plot_not_in_buffer`, `body_plot_not_in_buffer`, `zero_pair_plots_the_start`),
the registers and the stack (`eax_is_zero`, `ecx_not_kept`, `edx_not_kept`,
`ebx_not_restored`, `esi_not_restored`, `edi_not_restored`,
`ebp_not_restored`, `esp_off_by_four`, `saved_esi_missing`,
`saved_ebx_missing`, `saved_edi_missing`) and the blocks that must keep their
pattern (`points_written`, `heap_written`, `below_written`, `above_written`,
`globals_written`).
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn import UC_HOOK_CODE
from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_EBP,
                               UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EDI,
                               UC_X86_REG_ESI, UC_X86_REG_ESP, UC_X86_REG_EIP)

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x512A50
NAME = "buffer_line_walk"
STOCK = bytes.fromhex(
    "558bec83ec188b018b4904578b3a8b52042bc72bca85c08955f4750885c90f84"
    "a401000053568bd18bf00fafd10faff003d633f685d28975e87e14eb038d4900"
    "83c6018bde0fafde3bda7cf48975e8c1e01099f7fe897dfc8b3d38917c008945"
    "f08bc1c1e01099f7fe33c933db8945ec8b45f48945f8894df48da42400000000"
    "85c07c133b053c917c007d0b837dfc007c05397dfc7c70035df081fb00000100"
    "7d0881fb0000ffff7f1c8bc39981e2ffff000003c2c1f8100145fc69c00000ff"
    "ff03d88b45f8034dec81f9000001007d0881f90000ffff7f1c8bc19981e2ffff"
    "000003c2c1f8100145f869c00000ffff03c88b45f83975f40f8dc80000008345"
    "f401e979ffffff0faff8033d54917c008a4508037dfc88078b45f483c0013bc6"
    "8945f40f8d9d0000008da42400000000035df081fb000001007d0881fb0000ff"
    "ff7f1b8bc39981e2ffff000003c2c1f8100145fc03f869c00000ffff03d8837d"
    "fc007c628b3538917c003975fc7d57034dec81f9000001007d0881f90000ffff"
    "7f1e8bc19981e2ffff000003c2c1f8100145f80faff069c00000ffff03fe03c8"
    "8b45f885c07c1f3b053c917c007d178b45f48a550883c0013b45e888178945f4"
    "0f8c6affffff5e5b5f8be55dc20400cc")
WIDTH_AT, HEIGHT_AT, BASE_AT = 0x7C9138, 0x7C913C, 0x7C9154
GLOBALS_AT, GLOBALS_BYTES = 0x7C9130, 0x30   # the three words of it
W_OFFSET, H_OFFSET, BASE_OFFSET = 0x08, 0x0C, 0x24
PLOT_FIRST, PLOT_NEXT = 0x512B66, 0x512C0B   # the two MOV byte ptr [EDI],..
FAULT_AT = 0x512AA3               # the IDIV that takes the CPU exception


class Fault(Exception):
    """The step count is still 0 when the IDIV at 0x512aa3 runs: game.exe takes
    the CPU exception there. The rig's hook at that address raises this instead,
    because unicorn reports that exception on the first fault of a machine
    only."""
POINTS_BYTES, BUFFER_BYTES, HEAP_BYTES = 0x20, 0x400, 0x40
# the code puts a pixel at buffer + width * row + column with row < height and
# column < width and no bound of its own, so the cases keep width * height
# inside BUFFER_BYTES (the block the buffer is allocated from)
MASK = 0xFFFFFFFF
CALL_LIMIT = 200000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000     # where emu.call starts
ENTRY_ESP = SP_INIT - 8           # emu.call pushes RET_MAGIC and the one argument
FRAME_EBP = ENTRY_ESP - 4         # the PUSH EBP of 0x512a50
ESP_AFTER_RET = ENTRY_ESP + 8     # the RET 0x4 over the return word and the argument
FRAME_LOW = FRAME_EBP - 0x24      # the deepest slot, the saved ESI
FRAME, BELOW, ABOVE = 0x34, 0x20, 0x20
BELOW_LOW = FRAME_LOW - BELOW
ABOVE_LOW = FRAME_LOW + FRAME
# the words of the frame, from FRAME_LOW: the three saved registers, the six
# locals of SUB ESP,0x18, the saved EBP, the return word and the argument
OFF_ESI, OFF_EBX, OFF_EDI = 0x00, 0x04, 0x08
OFF_SAVED_EBP, OFF_RET, OFF_ARG = 0x24, 0x28, 0x2C
SLOT_NAME = {0x04: "x_pixel", 0x08: "y_pixel", 0x0C: "step", 0x10: "step_x",
             0x14: "step_y", 0x18: "steps"}
SLOT_OFFSET = {slot: 0x24 - slot for slot in SLOT_NAME}
POINT_P, POINT_Q = 0x00, 0x10     # the two point pairs inside the point block


def signed(value):
    """A 32-bit word as the signed value the CMPs and the jumps read."""
    return value - 0x100000000 if value & 0x80000000 else value


def word(value):
    return value & MASK


def pattern(size, seed):
    """A block with no zero byte in it, so a stored 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return struct.pack("<I", value & MASK)


def idiv(dividend, divisor):
    """x86 IDIV: the quotient truncated toward zero, the remainder with the
    sign of the dividend; both as the words the machine keeps."""
    quotient = abs(dividend) // abs(divisor)
    if (dividend < 0) != (divisor < 0):
        quotient = -quotient
    return word(quotient), word(dividend - quotient * divisor)


def round_arm(acc):
    """CMP acc,0x10000 / JGE, then CMP acc,0xffff0000 / JG: an accumulator is
    taken off in whole pixels when it holds one of them or more."""
    return signed(acc) >= 0x10000 or signed(acc) <= -0x10000


def take(acc, step):
    """ADD the step into one accumulator and take the whole pixels off it:
    (the accumulator after, the pixels taken, the EDX the AND leaves or None
    when the arm did not run)."""
    acc = word(acc + step)
    if not round_arm(acc):
        return acc, None, None
    high = 0xFFFF if acc & 0x80000000 else 0
    pixels = signed(word(acc + high)) >> 16
    return word(acc - word(pixels << 16)), pixels, high





def walk(case, buffer, mutation=None):
    """The disassembly transcribed: the bytes the walk writes, in the order the
    code writes them; the six local slots as the walk leaves them; the registers
    the epilogue and the RET leave."""
    width, height = case["width"], case["height"]
    colour = case["colour"] & 0xFF
    if mutation == "colour_is_the_high_byte":
        colour = (case["colour"] >> 8) & 0xFF
    to_x, to_y = word(case["px"]), word(case["py"])     # the pair ECX points at
    from_x, from_y = word(case["qx"]), word(case["qy"])  # the pair EDX points at
    if mutation == "endpoints_swapped":
        to_x, to_y, from_x, from_y = from_x, from_y, to_x, to_y
    eax = to_x                             # 0x512a56 MOV EAX,[ECX]
    ecx = to_y                             # 0x512a58 MOV ECX,[ECX+0x4]
    edi = from_x                           # 0x512a5c MOV EDI,[EDX]
    edx = from_y                           # 0x512a5e MOV EDX,[EDX+0x4]
    dx = word(eax - edi)                   # 0x512a61 SUB EAX,EDI
    dy = word(ecx - edx)                   # 0x512a63 SUB ECX,EDX
    slots = {0x0C: from_y}                 # 0x512a67 MOV [EBP-0xc],EDX
    plots = []
    if dx == 0 and dy == 0:                # 0x512a6a JNZ, 0x512a6e JZ
        if mutation == "zero_pair_plots_the_start":
            plots.append(("first",
                          word(word(width * from_y) + buffer
                               + from_x), colour))
        # 0x512c18: POP EDI and the epilogue, EBX and ESI having not been pushed
        return {"plots": tuple(plots), "slots": slots, "eax": 0, "early": True,
                "ecx": word(dy), "edx": from_y, "ebx": case["ebx_in"],
                "esi": case["esi_in"], "edi": case["edi_in"],
                "ebp": case["ebp_in"]}
    edx = word(dy * dy)                     # 0x512a7a IMUL EDX,ECX
    esi = word(dx * dx)                     # 0x512a7d IMUL ESI,EAX
    edx = word(esi) if mutation == "d2_is_dx_only" else word(edx + esi)
    esi = 0                                 # 0x512a82 XOR ESI,ESI
    slots[0x18] = 0                         # 0x512a86 MOV [EBP-0x18],ESI
    if signed(edx) > 0 or mutation == "squared_length_guard_dropped":
                                       # 0x512a89 JLE 0x512a9f
        while True:                         # 0x512a90
            esi = word(esi + 1)
            if signed(word(esi * esi)) >= signed(edx):
                break
        slots[0x18] = esi                   # 0x512a9c MOV [EBP-0x18],ESI
        if mutation == "steps_off_by_one":
            esi = word(esi + 1)
            slots[0x18] = esi
    steps = esi
    if steps == 0:
        if mutation != "zero_steps_does_not_fault":
            raise Fault()
        steps = 1
    # 0x512a9f..0x512ab7: the two steps as 16.16 words
    if mutation == "steps_drop_the_shift":
        step_x = word(signed(dx) // signed(steps))
        step_y = word(signed(dy) // signed(steps))
        edx = 0
    else:
        step_x, edx = idiv(signed(word(dx << 16)), signed(steps))
        step_y, edx = idiv(signed(word(dy << 16)), signed(steps))
    slots[0x04] = from_x                    # 0x512aa5 MOV [EBP-0x4],EDI
    if mutation == "walk_starts_at_the_other_pair":
        slots[0x04] = to_x
    edi = width                             # 0x512aa8 MOV EDI,[DAT_007c9138]
    slots[0x10] = step_y if mutation == "steps_are_swapped" else step_x
    slots[0x14] = step_x if mutation == "steps_are_swapped" else step_y
    ecx = 0                                 # 0x512ab9 XOR ECX,ECX
    ebx = 0                                 # 0x512abb XOR EBX,EBX
    eax = slots[0x0C]                       # 0x512ac0, the row the walk stands on
    slots[0x08] = eax                       # 0x512ac3
    if mutation == "walk_starts_at_the_other_pair":
        slots[0x08] = to_y
    slots[0x0C] = 0                         # 0x512ac6, the step counter
    limit = slots[0x18]
    index = 0

    def done(final_eax):
        """The epilogue at 0x512c16: the three POPs put the incoming registers
        back and the RET 0x4 leaves the entry ESP + 8."""
        return {"plots": tuple(plots), "slots": slots, "eax": word(final_eax),
                "early": False, "ecx": word(ecx), "edx": word(edx),
                "ebx": case["ebx_in"],
                "esi": case["esi_in"], "edi": case["edi_in"],
                "ebp": case["ebp_in"]}

    while True:
        # ---- 0x512ad0: the clip test on the pixel the walk stands on
        rows = (signed(eax) >= 0 and signed(eax) < signed(height)
                and signed(slots[0x04]) >= 0 and signed(slots[0x04]) < signed(edi))
        if mutation == "row_low_test_dropped":
            rows = (signed(eax) < signed(height)
                    and signed(slots[0x04]) >= 0 and signed(slots[0x04]) < signed(edi))
        elif mutation == "row_high_test_off_by_one":
            rows = (signed(eax) >= 0 and signed(eax) <= signed(height)
                    and signed(slots[0x04]) >= 0 and signed(slots[0x04]) < signed(edi))
        elif mutation == "column_low_test_dropped":
            rows = (signed(eax) >= 0 and signed(eax) < signed(height)
                    and signed(slots[0x04]) < signed(edi))
        elif mutation == "column_high_test_off_by_one":
            rows = (signed(eax) >= 0 and signed(eax) < signed(height)
                    and signed(slots[0x04]) <= signed(edi))
        if rows:
            address = word(word(width * eax) + buffer)     # 0x512b57, 0x512b5a
            if mutation == "row_uses_the_height":
                address = word(word(height * eax) + buffer)
            elif mutation == "plot_drops_the_base":
                address = word(word(width * eax))
            address = word(address + slots[0x04])          # 0x512b63
            if mutation == "plot_address_off_by_one":
                address = word(address + 1)
            plots.append(("first", address, colour))       # 0x512b66
            edi = address                                  # the body keeps it
            index = word(index + 1)                        # 0x512b68..0x512b70
            slots[0x0C] = index
            if signed(index) >= signed(steps):             # 0x512b6e CMP EAX,ESI
                return done(index)
            break                                          # 0x512b79, the body
        # ---- 0x512ae7: both accumulators take their step
        ebx, taken, high = take(ebx, slots[0x10])
        if taken is not None:
            if mutation != "column_store_dropped":
                slots[0x04] = word(slots[0x04] + taken)
            edx = high                                     # 0x512afd
            eax = slots[0x08]                              # 0x512b13
        ecx, taken, high = take(ecx, slots[0x14])
        if taken is not None:
            if mutation != "row_store_dropped":
                slots[0x08] = word(slots[0x08] + taken)
            edx = high                                     # 0x512b2c
            eax = slots[0x08]                              # 0x512b42
        end = signed(index) < signed(steps) if mutation == "steps_test_inverted" \
            else signed(index) >= signed(steps)           # 0x512b45
        if end:
            return done(eax)
        index = word(index + 1)                            # 0x512b4e
        slots[0x0C] = index
    # ---- 0x512b80: the body the code runs once a pixel was written
    while True:
        ebx, taken, high = take(ebx, slots[0x10])
        if taken is not None:
            slots[0x04] = word(slots[0x04] + taken)       # 0x512ba1
            edi = word(edi + taken)                      # 0x512ba4
            edx = high                                   # 0x512b96
            eax = word(taken * -0x10000)                 # 0x512ba6
        if (mutation != "body_column_low_test_dropped"
                and signed(slots[0x04]) < 0):             # 0x512bae
            return done(eax)
        esi = width                                      # 0x512bb4
        if mutation != "body_column_high_test_dropped" and signed(
                slots[0x04]) >= signed(esi):              # 0x512bbd
            return done(eax)
        ecx, taken, high = take(ecx, slots[0x14])
        if taken is not None:
            slots[0x08] = word(slots[0x08] + taken)      # 0x512be0
            edi = word(edi + word(width * taken))        # 0x512be3, 0x512bec
            edx = high                                   # 0x512bd5
            eax = word(taken * -0x10000)                 # 0x512be6
        eax = slots[0x08]                                 # 0x512bf0
        if mutation != "body_row_low_test_dropped" and signed(eax) < 0:
            return done(eax)                             # 0x512bf5
        if mutation != "body_row_high_test_dropped" and signed(
                eax) >= signed(height):                  # 0x512bf7
            return done(eax)
        plots.append(("next", word(edi), colour))        # 0x512c0b
        edx = word((edx & 0xFFFFFF00) | colour)          # 0x512c02 MOV DL,..
        index = word(index + 1)                          # 0x512bff..0x512c0d
        slots[0x0C] = index
        if signed(index) >= signed(limit):               # 0x512c08 CMP EAX,[EBP-0x18]
            return done(index)


FIELDS = ("px", "py", "qx", "qy", "colour", "width", "height", "ebx_in",
          "esi_in", "edi_in", "ebp_in", "seed")


def fields(case):
    """One case by name; the order of the tuple is written here once."""
    return dict(zip(FIELDS, case, strict=True))


def fixed_cases():
    """(px, py, qx, qy, colour, width, height) per row: a walk inside the
    buffer, one with each delta 0, the two deltas 0, a walk that leaves the
    buffer on each of the four sides in the body, the same from outside the
    buffer, a walk that stays outside it, the buffer's corner, negative
    deltas, a zero width and a zero height, and one whose colour word has two
    different bytes."""
    rows = (
        (0x0000000A, 0x0000000A, 0x00000002, 0x00000002, 0x000000A5,
         0x00000010, 0x00000010),      # a diagonal, the step count ends it
        (0x00000005, 0x00000009, 0x00000005, 0x00000001, 0x0000003C,
         0x00000010, 0x00000010),      # one column: the delta x is 0
        (0x00000009, 0x00000004, 0x00000001, 0x00000004, 0x00000077,
         0x00000010, 0x00000010),      # one row: the delta y is 0
        (0x00000005, 0x00000005, 0x00000005, 0x00000005, 0x00000000,
         0x00000010, 0x00000010),      # both deltas 0: nothing is written
        (0x00000014, 0x00000005, 0x00000002, 0x00000005, 0x000012A5,
         0x00000010, 0x00000010),      # out past the last column
        (0xFFFFFFFD, 0x00000005, 0x00000005, 0x00000005, 0x0000001B,
         0x00000010, 0x00000010),      # out past the first column
        (0x00000005, 0xFFFFFFFD, 0x00000005, 0x00000005, 0x000000C3,
         0x00000010, 0x00000010),      # out past the first row
        (0x00000005, 0x00000005, 0x00000005, 0x00000014, 0x0000005A,
         0x00000010, 0x00000010),      # it starts past the last row
        (0x00000002, 0xFFFFFFFD, 0x00000002, 0x00000014, 0x000000E1,
         0x00000010, 0x00000010),      # in from past the last row, out below
        (0x00000002, 0x00000005, 0x00000002, 0xFFFFFFFD, 0x0000002D,
         0x00000010, 0x00000010),      # in from past the first row
        (0x00000002, 0x0000000E, 0x00000002, 0x00000014, 0x00000096,
         0x00000010, 0x00000010),      # the last step is the first one in
        (0x00000002, 0x00000019, 0x00000002, 0x00000014, 0x00000000,
         0x00000010, 0x00000010),      # the whole walk is outside it
        (0x00000003, 0x00000003, 0x00000000, 0x00000000, 0x000000FF,
         0x00000004, 0x00000004),      # a 4x4 buffer from its corner
        (0x00000002, 0x00000002, 0x0000000E, 0x0000000E, 0x0000006B,
         0x00000010, 0x00000010),      # both deltas negative
        (0x00000005, 0x00000005, 0x00000005, 0x00000001, 0x00000018,
         0x00000010, 0x00000000),      # a height of 0: no row is in it
        (0x00000009, 0x00000004, 0x00000001, 0x00000004, 0x00000018,
         0x00000000, 0x00000010),      # a width of 0: no column is in it
        (0x00000001, 0x00000000, 0x00000000, 0x00000001, 0x0000004E,
         0x00000002, 0x00000002),      # a 2x2 buffer, two steps
        (0x00000002, 0x00000005, 0x00000014, 0x00000005, 0x00000073,
         0x00000010, 0x00000010),      # in from past the last column
        (0x00000014, 0x00000005, 0xFFFFFFFD, 0x00000005, 0x000000B2,
         0x00000010, 0x00000010),      # in from before the first column
        (0x00010005, 0x0000000A, 0x00000005, 0x0000000A, 0x00000031,
         0x00000010, 0x00000010),      # delta x 0x10000, delta y 0: the
                                       # squared length wraps to 0, no walk
        (0x00000005, 0x00010005, 0x00000005, 0x00000005, 0x000000C7,
         0x00000010, 0x00000010),      # delta x 0, delta y 0x10000: the same
        (0x0000000A, 0x00000006, 0x00000002, 0x00000002, 0x00000063,
         0x00000020, 0x00000008),      # a 32x8 buffer: the stride of a row is
                                       # the width, not the height
        (0x00000005, 0x00000014, 0x00000005, 0x0000000D, 0x00000099,
         0x00000010, 0x00000010),      # it starts inside and the body walks
                                       # past the last row
    )
    return [(px, py, qx, qy, colour, width, height,
             0x0B000000 + index, 0x0C000000 + index, 0x0D000000 + index,
             0x0E000000 + index, index)
            for index, (px, py, qx, qy, colour, width, height) in enumerate(rows)]


def random_case(rng):
    """One generated case. Four runs in five walk inside the buffer, so the
    first pixel passes the clip test and the body writes the rest; one in five
    takes one of ten edges: a delta of 0, one column, one row, a start outside
    the buffer above or to its right, both deltas negative, a start below the
    buffer, a width of 0, a height of 0, or a delta of 0x10000 with no delta in
    y, whose squared length wraps to 0 and takes the IDIV at 0x512aa3. The
    coordinates stay within the buffer's own span, so the step count stays
    small and the walk ends inside the instruction limit."""
    width, height = rng.choice(((0x04, 0x04), (0x08, 0x08), (0x10, 0x10),
                                (0x20, 0x10), (0x10, 0x20), (0x08, 0x40),
                                (0x40, 0x10), (0x20, 0x20)))
    colour = rng.randrange(0x100)
    if rng.random() < 0.8:
        span = min(width, height) + 2
        qx, qy = rng.randrange(-2, span), rng.randrange(-2, span)
        px = word(qx + rng.randrange(-span, span + 1))
        py = word(qy + rng.randrange(-span, span + 1))
    else:
        edge = rng.randrange(10)
        qx, qy = rng.randrange(width), rng.randrange(height)
        px, py = qx, qy
        colour = rng.randrange(0x10000)          # the high byte may differ
        if edge == 0:                            # both deltas 0: no walk
            pass
        elif edge == 1:                          # one column
            py = height - 1
        elif edge == 2:                          # one row
            px = width - 1
        elif edge == 3:                          # the start above the buffer
            qy = height + rng.randrange(1, 4)
        elif edge == 4:                          # the start right of it
            qx = width + rng.randrange(1, 4)
        elif edge == 5:                          # negative deltas
            px = word(qx - rng.randrange(1, width + 1))
            py = word(qy - rng.randrange(1, height + 1))
        elif edge == 6:                          # the start below the buffer
            qy = word(-rng.randrange(1, 4))
        elif edge == 7:                          # a width of 0
            width = 0
            py = word(qy + height)
        elif edge == 8:                          # a height of 0
            height = 0
            px = word(qx + width)
        else:                                    # the squared length wraps to 0
            px = word(qx + 0x10000)
    return (px, py, qx, qy, colour, width, height,
            rng.randrange(0x1000000), rng.randrange(0x1000000),
            rng.randrange(0x1000000), rng.randrange(0x1000000),
            rng.randrange(0x10000))


def globals_image(case, buffer, mutation=None):
    """The 0x30 bytes at 0x7c9130 as the case plants them."""
    data = bytearray(pattern(GLOBALS_BYTES, (case["seed"] + 5) & 0x7F))
    data[W_OFFSET:W_OFFSET + 4] = dword(case["width"])
    data[H_OFFSET:H_OFFSET + 4] = dword(case["height"])
    data[BASE_OFFSET:BASE_OFFSET + 4] = dword(buffer)
    if mutation == "globals_written":
        data[BASE_OFFSET + 8] ^= 0x55
    return bytes(data)


def points_image(case, mutation=None):
    """The point block: the pattern with the two pairs the case carries."""
    data = bytearray(pattern(POINTS_BYTES, (case["seed"] + 11) & 0x7F))
    for offset, value in ((POINT_P, case["px"]), (POINT_P + 4, case["py"]),
                          (POINT_Q, case["qx"]), (POINT_Q + 4, case["qy"])):
        data[offset:offset + 4] = dword(value)
    if mutation == "points_written":
        data[POINT_P + 0x0C] ^= 0x55
    return bytes(data)


def buffer_image(case, buffer, walked, mutation=None):
    """The buffer with the pixels the walk writes."""
    data = bytearray(pattern(BUFFER_BYTES, (case["seed"] + 7) & 0x7F))
    for site, address, value in walked["plots"]:
        if mutation == "first_plot_not_in_buffer" and site == "first":
            continue
        if mutation == "body_plot_not_in_buffer" and site == "next":
            continue
        index = address - buffer
        if 0 <= index < len(data):
            data[index] = value
    return bytes(data)


def frame_image(case, walked, mutation=None):
    """The stack as the call should leave it: the pattern with the three saved
    registers, the six local slots, the saved EBP, the return word and the
    argument."""
    data = bytearray(pattern(FRAME, (case["seed"] + 3) & 0x7F))
    writes = [(OFF_EDI, case["edi_in"]), (OFF_SAVED_EBP, case["ebp_in"]),
              (OFF_RET, emu.RET_MAGIC), (OFF_ARG, case["colour"])]
    if not walked["early"]:
        writes += [(OFF_ESI, case["esi_in"]), (OFF_EBX, case["ebx_in"])]
    for slot, value in walked["slots"].items():
        if mutation == "zero_pair_store_dropped" and slot == 0x0C:
            continue
        if mutation == "step_x_store_dropped" and slot == 0x10:
            continue
        writes.append((SLOT_OFFSET[slot], value))
    gone = {"saved_esi_missing": OFF_ESI, "saved_ebx_missing": OFF_EBX,
            "saved_edi_missing": OFF_EDI}
    if mutation in gone:
        writes = [row for row in writes if row[0] != gone[mutation]]
    for offset, value in writes:
        data[offset:offset + 4] = dword(value)
    return bytes(data)


def plan(case, places, mutation=None):
    """Everything one case should leave, from the case's words and the
    disassembly: the pixels in order, the frame, the registers and the blocks
    nothing writes."""
    raw = fields(case)
    points, buffer, heap = places
    try:
        walked = walk(raw, buffer, mutation)
    except Fault:
        # the run stops at the IDIV with the step count at 0. The frame then
        # holds the three saved registers, the saved EBP, the return word, the
        # argument and the two slots the walk wrote before it, and the
        # registers are the ones the SHL and the CDQ of 0x512a9f..0x512aa2 left
        dx = word(raw["px"] - raw["qx"])
        dy = word(raw["py"] - raw["qy"])
        return {"plots": (),
                "frame": frame_image(raw, {"early": False,
                                           "slots": {0x0C: raw["qy"], 0x18: 0}}),
                "eax": word(word(dx << 16)),
                "ecx": dy,
                "edx": 0xFFFFFFFF if signed(word(dx << 16)) < 0 else 0,
                "ebx": raw["ebx_in"], "esi": 0, "edi": raw["qx"],
                "ebp": FRAME_EBP, "esp": FRAME_LOW, "fault": FAULT_AT,
                "buffer": bytes(pattern(BUFFER_BYTES, (raw["seed"] + 7) & 0x7F)),
                "points": points_image(raw, mutation),
                "globals": globals_image(raw, buffer, mutation),
                "below": bytes(pattern(BELOW, (raw["seed"] + 4) & 0x7F)),
                "above": bytes(pattern(ABOVE, (raw["seed"] + 6) & 0x7F)),
                "heap": bytes(pattern(HEAP_BYTES, (raw["seed"] + 2) & 0x7F))}
    data = bytearray(pattern(HEAP_BYTES, (raw["seed"] + 2) & 0x7F))
    if mutation == "heap_written":
        data[0x08] ^= 0x55
    below = bytearray(pattern(BELOW, (raw["seed"] + 4) & 0x7F))
    if mutation == "below_written":
        below[0x10] ^= 0x55
    above = bytearray(pattern(ABOVE, (raw["seed"] + 6) & 0x7F))
    if mutation == "above_written":
        above[0x08] ^= 0x55
    return {
        "plots": walked["plots"],
        "frame": frame_image(raw, walked, mutation),
        "buffer": buffer_image(raw, buffer, walked, mutation),
        "points": points_image(raw, mutation),
        "globals": globals_image(raw, buffer, mutation),
        "below": bytes(below),
        "above": bytes(above),
        "heap": bytes(data),
        "eax": 0 if mutation == "eax_is_zero" else walked["eax"],
        "ecx": 0 if mutation == "ecx_not_kept" else walked["ecx"],
        "edx": 0 if mutation == "edx_not_kept" else walked["edx"],
        "ebx": 0 if mutation == "ebx_not_restored" else raw["ebx_in"],
        "esi": 0 if mutation == "esi_not_restored" else raw["esi_in"],
        "edi": 0 if mutation == "edi_not_restored" else raw["edi_in"],
        "ebp": 0 if mutation == "ebp_not_restored" else raw["ebp_in"],
        "esp": ESP_AFTER_RET - 4 if mutation == "esp_off_by_four"
               else ESP_AFTER_RET,
        "fault": 0,
    }


OBSERVABLES = ("fault", "plots", "frame", "buffer", "points", "globals",
               "below", "above", "heap", "eax", "ecx", "edx", "ebx", "esi",
               "edi", "ebp", "esp")

MUTATIONS = ("colour_is_the_high_byte", "endpoints_swapped",
             "zero_pair_plots_the_start", "zero_pair_store_dropped",
             "d2_is_dx_only", "squared_length_guard_dropped",
             "zero_steps_does_not_fault", "steps_off_by_one",
             "steps_test_inverted",
             "steps_drop_the_shift", "steps_are_swapped",
             "walk_starts_at_the_other_pair", "row_low_test_dropped",
             "row_high_test_off_by_one", "column_low_test_dropped",
             "column_high_test_off_by_one", "body_row_low_test_dropped",
             "body_row_high_test_dropped", "body_column_low_test_dropped",
             "body_column_high_test_dropped", "row_uses_the_height",
             "plot_drops_the_base", "plot_address_off_by_one",
             "first_plot_not_in_buffer", "body_plot_not_in_buffer",
             "column_store_dropped", "row_store_dropped", "step_x_store_dropped",
             "eax_is_zero", "ecx_not_kept", "edx_not_kept", "ebx_not_restored",
             "esi_not_restored", "edi_not_restored", "ebp_not_restored",
             "esp_off_by_four", "saved_esi_missing", "saved_ebx_missing",
             "saved_edi_missing", "points_written", "heap_written",
             "below_written", "above_written", "globals_written")


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if key in ("frame", "buffer", "points", "globals", "below", "above", "heap"):
        for i in range(min(len(got), len(want))):
            if got[i] != want[i]:
                return (f"{key}[{i}]: got=0x{got[i]:02x} want=0x{want[i]:02x} "
                        f"(length {len(got)}/{len(want)})")
        return f"{key} length got={len(got)} want={len(want)}"
    if key == "plots":
        for i in range(max(len(got), len(want))):
            left = got[i] if i < len(got) else None
            right = want[i] if i < len(want) else None
            if left != right:
                return f"plots[{i}]: got={left!r} want={right!r}"
        return f"plots count got={len(got)} want={len(want)}"
    if isinstance(got, int) and isinstance(want, int):
        return f"got=0x{got:08x} want=0x{want:08x}"
    return f"got={got!r} want={want!r}"


class Rig:
    """One emulator with the draw buffer's three words and the two plot sites
    watched; each case plants the two point pairs, the buffer and the frame."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        if bytes(machine.read(FUNC, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} is not the {len(STOCK)} bytes "
                             "the oracle rebuilds")
        self.points = machine.alloc(POINTS_BYTES, zero=False)
        self.buffer = machine.alloc(BUFFER_BYTES, zero=False)
        self.heap = machine.alloc(HEAP_BYTES, zero=False)
        self.places = (self.points, self.buffer, self.heap)
        self.plots = ()
        machine.mu.hook_add(UC_HOOK_CODE, self.on_first,
                            begin=PLOT_FIRST, end=PLOT_FIRST)
        machine.mu.hook_add(UC_HOOK_CODE, self.on_next,
                            begin=PLOT_NEXT, end=PLOT_NEXT)
        machine.mu.hook_add(UC_HOOK_CODE, self.on_idiv,
                            begin=FAULT_AT, end=FAULT_AT)

    def on_idiv(self, mu, address, size, user):
        """0x512aa3 IDIV ESI. With the step count at 0 the machine takes the
        #DE and stops there; unicorn reports that exception only on the first
        fault of a machine, so the hook ends the case itself."""
        if mu.reg_read(UC_X86_REG_ESI) == 0:
            raise Fault()

    def on_first(self, mu, address, size, user):
        """0x512b66 MOV byte ptr [EDI],AL: the pixel the clip test passed."""
        self.plots += (("first", mu.reg_read(UC_X86_REG_EDI),
                        mu.reg_read(UC_X86_REG_EAX) & 0xFF),)

    def on_next(self, mu, address, size, user):
        """0x512c0b MOV byte ptr [EDI],DL: the pixels the body writes."""
        self.plots += (("next", mu.reg_read(UC_X86_REG_EDI),
                        mu.reg_read(UC_X86_REG_EDX) & 0xFF),)

    def run(self, case):
        """Plant the blocks and the frame, call the function with the one
        argument and the case's registers, and return what it left behind."""
        case = fields(case)
        machine = self.machine
        mu = machine.mu
        seed = case["seed"]
        self.plots = ()
        machine.mu.mem_write(GLOBALS_AT,
                             globals_image(case, self.buffer))
        machine.mu.mem_write(self.points, points_image(case))
        machine.mu.mem_write(self.buffer, pattern(BUFFER_BYTES, (seed + 7) & 0x7F))
        machine.mu.mem_write(self.heap, pattern(HEAP_BYTES, (seed + 2) & 0x7F))
        machine.mu.mem_write(FRAME_LOW, pattern(FRAME, (seed + 3) & 0x7F))
        machine.mu.mem_write(BELOW_LOW, pattern(BELOW, (seed + 4) & 0x7F))
        machine.mu.mem_write(ABOVE_LOW, pattern(ABOVE, (seed + 6) & 0x7F))
        try:
            machine.call(FUNC, case["colour"], ecx=self.points + POINT_P,
                         edx=self.points + POINT_Q,
                         regs={"ebx": case["ebx_in"], "esi": case["esi_in"],
                               "edi": case["edi_in"], "ebp": case["ebp_in"]},
                         limit=CALL_LIMIT)
        except Fault:
            fault = mu.reg_read(UC_X86_REG_EIP)     # the IDIV at 0x512aa3
        else:
            fault = 0
        return {
            "fault": fault,
            "plots": self.plots,
            "frame": bytes(machine.read(FRAME_LOW, FRAME)),
            "buffer": bytes(machine.read(self.buffer, BUFFER_BYTES)),
            "points": bytes(machine.read(self.points, POINTS_BYTES)),
            "globals": bytes(machine.read(GLOBALS_AT, GLOBALS_BYTES)),
            "below": bytes(machine.read(BELOW_LOW, BELOW)),
            "above": bytes(machine.read(ABOVE_LOW, ABOVE)),
            "heap": bytes(machine.read(self.heap, HEAP_BYTES)),
            "eax": mu.reg_read(UC_X86_REG_EAX),
            "ecx": mu.reg_read(UC_X86_REG_ECX),
            "edx": mu.reg_read(UC_X86_REG_EDX),
            "ebx": mu.reg_read(UC_X86_REG_EBX),
            "esi": mu.reg_read(UC_X86_REG_ESI),
            "edi": mu.reg_read(UC_X86_REG_EDI),
            "ebp": mu.reg_read(UC_X86_REG_EBP),
            "esp": mu.reg_read(UC_X86_REG_ESP),
            "eip": mu.reg_read(UC_X86_REG_EIP),
        }


def check(exe, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rig = Rig(str(exe))
    rng = random.Random(seed)
    cases = fixed_cases()
    cases.extend(random_case(rng) for _ in range(max(0, count - len(cases))))
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = plan(case, rig.places, mutation)
        for key in OBSERVABLES:
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} {NAME} inputs={case!r} "
                        f"{key}: {describe(key, got[key], want[key])}")
        if got["eip"] != emu.RET_MAGIC and not want["fault"]:
            return (f"case {number} FUN_{FUNC:08x} {NAME} did not return: "
                    f"eip={got['eip']:08x}")
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=300)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count < 1:
        raise SystemExit("--count must be at least 1")
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if not exe.exists():
        raise SystemExit(f"{exe} does not exist")
    if hashlib.sha256(exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    fixed = len(fixed_cases())
    difference = check(exe, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {max(args.count, fixed)} cases for FUN_{FUNC:08x} {NAME} "
          f"({fixed} of them fixed)")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(exe, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()