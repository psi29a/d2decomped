# SPDX-License-Identifier: GPL-3.0-or-later
"""The 0x507dc0 kind-10 red rectangle draw of game.exe 1.14d, against a model
transcribed from its disassembly.

Run: cd tools/emu && .venv/bin/python kind10_draw_red_rect.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00507dc0

`FUN_00507dc0` (136 bytes, 0x507dc0..0x507e48) is the draw method of a kind-10
control: a thiscall on the control in ECX with no stack words and a bare RET.
It insists the kind word at `+0` is 10, then requires the flags word at `+0x8`
to carry the bit the dwords at 0x6ce270 and 0x6ce268 ask for (the entry tests
0x6ce270 first). When the flags allow it, the entry asks the palette lookup at
0x4fb180 for the nearest palette colour of (0xff, 0, 0), loads the width units
at `+0x14` and the scale float at `+0x40`, asks the truncation helper at
0x682fd0 for the whole count, and hands the rect renderer at 0x4f6300 six
words: the left at `+0xc`, the top at `+0x10`, the right (the truncated width
plus the left), the bottom (the height at `+0x18` plus the top), the colour
byte and the draw mode 5. The kind-10 builder at 0x507e50 stores the method at
`+0x1c` and defaults the scale at `+0x40` to 0.0f. The entry answers 1 on the
draw half and 0 when the flags word turns it away.

    00507dc0  PUSH EBP
    00507dc1  MOV EBP,ESP
    00507dc3  PUSH ECX
    00507dc4  PUSH ESI
    00507dc5  MOV ESI,ECX                   ; the control
    00507dc7  CMP dword ptr [ESI],0xa
    00507dca  JZ 0x00507de8
    00507dcc  PUSH 0x4f                     ; line 79
    00507dce  CALL 0x00408090               ; hands back its call site
    00507dd3  PUSH EAX
    00507dd4  PUSH 0x6cc837                 ; the empty file name
    00507dd9  CALL 0x00408a60               ; the diagnostic
    00507dde  ADD ESP,0xc
    00507de1  PUSH -0x1
    00507de3  CALL 0x00681e09               ; the fatal exit
    00507de8  MOV EAX,dword ptr [ESI + 0x8] ; the flags
    00507deb  TEST dword ptr [0x6ce270],EAX
    00507df1  JZ 0x00507e41
    00507df3  TEST dword ptr [0x6ce268],EAX
    00507df9  JZ 0x00507e41
    00507dfb  PUSH EBX
    00507dfc  PUSH EDI
    00507dfd  PUSH 0x0
    00507dff  PUSH 0x0
    00507e01  PUSH 0xff
    00507e06  CALL 0x004fb180               ; the palette lookup, RET 0xc
    00507e0b  FILD dword ptr [ESI + 0x14]   ; the width units
    00507e0e  MOV EDI,dword ptr [ESI + 0x10]; the top
    00507e11  MOV ECX,dword ptr [ESI + 0x18]; the height
    00507e14  FMUL dword ptr [ESI + 0x40]   ; the scale float
    00507e17  MOV EBX,dword ptr [ESI + 0xc] ; the left
    00507e1a  MOV byte ptr [EBP - 0x4],AL   ; the colour byte, over the saved ECX
    00507e1d  MOV EAX,dword ptr [EBP - 0x4]
    00507e20  PUSH 0x5                      ; the draw mode
    00507e22  PUSH EAX                      ; the colour
    00507e23  ADD ECX,EDI                   ; the height plus the top
    00507e25  PUSH ECX                      ; the bottom
    00507e26  CALL 0x00682fd0               ; the truncation helper, bare RET
    00507e2b  ADD EAX,EBX                   ; the right
    00507e2d  PUSH EAX
    00507e2e  PUSH EDI
    00507e2f  PUSH EBX
    00507e30  CALL 0x004f6300               ; the rect renderer, RET 0x18
    00507e35  POP EDI
    00507e36  POP EBX
    00507e37  MOV EAX,0x1
    00507e3c  POP ESI
    00507e3d  MOV ESP,EBP
    00507e3f  POP EBP
    00507e40  RET
    00507e41  XOR EAX,EAX
    00507e43  POP ESI
    00507e44  MOV ESP,EBP
    00507e46  POP EBP
    00507e47  RET

The byte store lands on the saved ECX slot, so the colour word the renderer
receives carries the control address's high bytes under the colour byte.
runtime-support.md "The internal-error path" describes the four-call sequence;
the oracle hooks the three callees and the exit hook raises, since the real
code does not pass it. The kind 10 at `+0` and the flags at `+0x8` are the
family's, as in the sibling scrollbar_timer_check. The two dwords at 0x6ce268
and 0x6ce270 come from the bit table (bit-ops.md); the oracle reads their live
values and folds them into the cases. `XrefsTo 0x507dc0` on 2026-12-11 lists
the one data reference at 0x507eb4 in the kind-10 builder at 0x507e50, which
stores the method at `+0x1c`. `Disasm 0x507dc0 0x507e48` on 2026-12-11.
`--mutation-check` plants one defect at a time in the model and requires each
of them to be caught. Checks game.exe only.
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn import x86_const
from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_EBP,
                               UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EDI,
                               UC_X86_REG_ESI, UC_X86_REG_EIP, UC_X86_REG_ESP)

import emu

FUNC = 0x507DC0
NAME = "kind10_draw_red_rect"
ADDRESS_CALL = 0x408090                   # FUN_00408090, hands back its call site
REPORT = 0x408A60                         # FUN_00408a60, the diagnostic
FATAL_EXIT = 0x681E09                     # FUN_00681e09, exit(-1)
PALETTE = 0x4FB180                        # the palette lookup, RET 0xc
TRUNCATE = 0x682FD0                       # the truncation helper, bare RET
RECT = 0x4F6300                           # the rect renderer, RET 0x18
FILE_NAME = 0x6CC837                      # DAT_006cc837, the empty file name
SITE = 0x507DD3                           # the address the CALL at 0x507dce left
REPORT_RETURN = 0x507DDE                  # the address the report CALL left
EXIT_RETURN = 0x507DE8                    # the address the exit CALL left
PALETTE_RETURN = 0x507E0B                 # the address the palette CALL left
TRUNC_RETURN = 0x507E2B                   # the address the truncate CALL left
RECT_RETURN = 0x507E35                    # the address the rect CALL left
LINE = 0x4F                               # line 79
KIND = 10                                 # the control kind the entry insists on
KIND_WORD = 0                             # the control's kind word
FLAGS = 8                                 # the control's flags word
X_FIELD = 0xC                             # the left of the rect
Y_FIELD = 0x10                            # the top of the rect
UNITS_FIELD = 0x14                        # the width units, a float
HEIGHT = 0x18                             # the height of the rect
SCALE = 0x40                              # the scale float, default 0.0f
METHOD = 0x1C                             # the draw method slot, written by the builder
MODE = 5                                  # the draw mode the renderer gets
RED = 0xFF                                # the palette lookup's first component
SUCCESS = 1                               # what the entry answers on the draw half
REFUSAL = 0                               # what it answers when the flags turn it away
MASK_FIRST = 0x6CE270                     # the dword the entry tests first
MASK_SECOND = 0x6CE268                    # the dword the entry tests second
CONTROL = emu.HEAP + 0x100400             # the control the entry reads
CONTROL_SIZE = 0x44                       # the size the kind-10 builder allocates
GUARD = emu.HEAP + 0x40000                # a buffer the entry must not touch
GUARD_SIZE = 0x20
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
STOCK = bytes.fromhex("55"                # PUSH EBP
                      "8bec"              # MOV EBP,ESP
                      "51"                # PUSH ECX
                      "56"                # PUSH ESI
                      "8bf1"              # MOV ESI,ECX
                      "833e0a"            # CMP dword ptr [ESI],0xa
                      "741c"              # JZ 0x507de8
                      "6a4f"              # PUSH 0x4f
                      "e8bd02f0ff"        # CALL 0x408090
                      "50"                # PUSH EAX
                      "6837c86c00"        # PUSH 0x6cc837
                      "e8820cf0ff"        # CALL 0x408a60
                      "83c40c"            # ADD ESP,0xc
                      "6aff"              # PUSH -0x1
                      "e821a01700"        # CALL 0x681e09
                      "8b4608"            # MOV EAX,[ESI+0x8]
                      "850570e26c00"      # TEST dword ptr [0x6ce270],EAX
                      "744e"              # JZ 0x507e41
                      "850568e26c00"      # TEST dword ptr [0x6ce268],EAX
                      "7446"              # JZ 0x507e41
                      "53"                # PUSH EBX
                      "57"                # PUSH EDI
                      "6a00"              # PUSH 0x0
                      "6a00"              # PUSH 0x0
                      "68ff000000"        # PUSH 0xff
                      "e87533ffff"        # CALL 0x4fb180
                      "db4614"            # FILD dword ptr [ESI+0x14]
                      "8b7e10"            # MOV EDI,[ESI+0x10]
                      "8b4e18"            # MOV ECX,[ESI+0x18]
                      "d84e40"            # FMUL dword ptr [ESI+0x40]
                      "8b5e0c"            # MOV EBX,[ESI+0xc]
                      "8845fc"            # MOV byte ptr [EBP-0x4],AL
                      "8b45fc"            # MOV EAX,[EBP-0x4]
                      "6a05"              # PUSH 0x5
                      "50"                # PUSH EAX
                      "03cf"              # ADD ECX,EDI
                      "51"                # PUSH ECX
                      "e8a5b11700"        # CALL 0x682fd0
                      "03c3"              # ADD EAX,EBX
                      "50"                # PUSH EAX
                      "57"                # PUSH EDI
                      "53"                # PUSH EBX
                      "e8cbe4feff"        # CALL 0x4f6300
                      "5f"                # POP EDI
                      "5b"                # POP EBX
                      "b801000000"        # MOV EAX,0x1
                      "5e"                # POP ESI
                      "8be5"              # MOV ESP,EBP
                      "5d"                # POP EBP
                      "c3"                # RET
                      "33c0"              # XOR EAX,EAX
                      "5e"                # POP ESI
                      "8be5"              # MOV ESP,EBP
                      "5d"                # POP EBP
                      "c3")               # RET
assert len(STOCK) == 0x507E48 - FUNC, f"STOCK is {len(STOCK)} bytes"
MASK = 0xFFFFFFFF
CALL_LIMIT = 20000
STACK_WINDOW = 0x40                       # the rect path reaches 0x30 below
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 4                   # the return word, no stack arguments
ESP_AFTER_RET = ENTRY_ESP + 4             # the bare RET pops the return word
EXIT_ESP = ENTRY_ESP - 0x14               # the frame plus one word, the exit has not popped
SAVED_EBP = 0x3C                          # ENTRY_ESP - 0x4, the PUSH EBP
SAVED_ECX = 0x38                          # ENTRY_ESP - 0x8, the PUSH ECX, the colour byte lands here
SAVED_ESI = 0x34                          # ENTRY_ESP - 0xC, the PUSH ESI
SAVED_EBX = 0x30                          # ENTRY_ESP - 0x10, the PUSH EBX
SAVED_EDI = 0x2C                          # ENTRY_ESP - 0x14, the PUSH EDI
MODE_WORD = 0x28                          # ENTRY_ESP - 0x18, the draw mode
COLOUR_WORD = 0x24                        # ENTRY_ESP - 0x1C, the colour
BOTTOM_WORD = 0x20                        # ENTRY_ESP - 0x20, the bottom
RIGHT_WORD = 0x1C                         # ENTRY_ESP - 0x24, the right
Y_WORD = 0x18                             # ENTRY_ESP - 0x28, the top
X_WORD = 0x14                             # ENTRY_ESP - 0x2C, the left
RECT_RETURN_WORD = 0x10                   # ENTRY_ESP - 0x30, the rect call site
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")
ENTRY_REGISTERS = ("eax", "ebx", "esi", "edi", "ebp")   # what regs supplies


class Fatal(Exception):
    """Raised inside the FUN_00681e09 hook, which the real code does not pass."""


def pattern(size, seed):
    """Deterministic non-zero bytes, so a missed write shows up."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return struct.pack("<I", value & MASK)


def float_bits(value):
    return struct.unpack("<I", struct.pack("<f", value))[0]


def incoming_of(seed):
    """The seven registers the entry sees."""
    low = seed & 0xFFFF
    return {"eax": 0x1A000000 + low, "ebx": 0x2B000000 + low,
            "ecx": 0x0C0C0000 + low, "edx": 0x99990000 + low,
            "esi": 0x5E000000 + low, "edi": 0x6F000000 + low,
            "ebp": 0x7FFE0000 + low}


def kind_ok(case, mutation=None):
    """Whether the control's kind word carries the kind 10."""
    kind = case[0]
    if mutation == "kind_test_is_missing":
        return True
    if mutation == "kind_compare_is_a_range_test":
        return kind >= KIND
    tag = kind
    if mutation == "kind_test_is_a_presence_test":
        tag = 1 if kind else 0
    return tag == KIND


def flags_ok(case, mutation=None, mask_first=0, mask_second=0):
    """Whether the flags word carries the bit both dwords ask for; the entry
    tests 0x6ce270 first."""
    flags = case[1]
    if mutation == "flags_test_reads_other_word":
        flags = case[2]
    if mutation == "tests_are_or_ed":
        return (flags & (mask_first | mask_second)) != 0
    first = True if mutation == "first_test_is_missing" \
        else (flags & mask_first) != 0
    if mutation == "second_test_is_missing":
        return first
    return first and (flags & mask_second) != 0


def rect_values(case, mutation=None):
    """The six words the rect renderer gets: the left, the top, the right, the
    bottom, the colour byte and the draw mode."""
    _kind, _flags, x, y, _units, height, _scale, colour, trunc, _seed = case
    if mutation == "truncate_answer_is_ignored":
        right = x
    elif mutation == "right_is_not_the_sum":
        right = trunc & MASK
    else:
        right = (trunc + x) & MASK
    bottom = height if mutation == "bottom_is_not_the_sum" \
        else (height + y) & MASK
    fill = colour & MASK if mutation == "colour_pushed_is_not_the_byte" \
        else (CONTROL & 0xFFFFFF00) | (colour & 0xFF)
    mode = MODE + 1 if mutation == "mode_pushed_is_not_five" else MODE
    if mutation == "rect_args_x_and_y_swapped":
        x, y = y, x
    return x & MASK, y & MASK, right, bottom, fill, mode


def control_image(case, mutation=None):
    """The control the case seeds, as the run leaves it in memory."""
    image = bytearray(pattern(CONTROL_SIZE, case[9]))
    image[KIND_WORD:KIND_WORD + 4] = dword(case[0])
    image[FLAGS:FLAGS + 4] = dword(case[1])
    image[X_FIELD:X_FIELD + 4] = dword(case[2])
    image[Y_FIELD:Y_FIELD + 4] = dword(case[3])
    image[UNITS_FIELD:UNITS_FIELD + 4] = dword(float_bits(case[4]))
    image[HEIGHT:HEIGHT + 4] = dword(case[5])
    image[SCALE:SCALE + 4] = dword(float_bits(case[6]))
    image[METHOD:METHOD + 4] = dword(FUNC)
    if mutation == "control_written":
        image = bytearray(b"\x00" * 4) + image[4:]
    return bytes(image)


def line_of(mutation):
    return LINE + 1 if mutation == "line_is_plus_one" else LINE


def model(case, mutation=None, mask_first=0, mask_second=0):
    """What the entry should leave: the seven registers, `ESP`, the calls it
    makes, the control, the guard and the two stack windows."""
    _kind, _flags, x, y, _units, height, _scale, colour, _trunc, seed = case
    incoming = incoming_of(seed)
    registers = dict(incoming)
    registers["ecx"] = CONTROL
    registers["esi"] = CONTROL
    calls = []
    good_kind = kind_ok(case, mutation)
    good_flags = good_kind and flags_ok(case, mutation, mask_first, mask_second)
    if not good_kind:
        registers["eax"] = REFUSAL       # the diagnostic answers 0, then the exit
        registers["esi"] = CONTROL
        registers["ebp"] = ENTRY_ESP - 4   # MOV EBP,ESP and the path has no POP
        site = SITE + 1 if mutation == "site_is_not_the_call_site" else SITE
        text = 0 if mutation == "text_word_is_not_the_file_name" else FILE_NAME
        if mutation != "address_call_missing":
            calls.append(("address", (site,)))
        if mutation != "report_call_missing":
            calls.append(("report", (text, site, line_of(mutation))))
        if mutation != "exit_call_missing":
            calls.append(("exit", (0 if mutation == "exit_word_is_not_minus_one"
                                   else MASK,)))
        esp = EXIT_ESP
    else:
        if not good_flags:
            registers["eax"] = (SUCCESS if mutation == "refusal_answer_is_one"
                                else REFUSAL)
            registers["esi"] = incoming["esi"]
            esp = ESP_AFTER_RET
        else:
            registers["esi"] = incoming["esi"]
            registers["ecx"] = (height if mutation == "final_ecx_is_not_the_bottom"
                                else (height + y) & MASK)
            registers["eax"] = (REFUSAL if mutation == "success_answer_is_zero"
                                else SUCCESS)
            _lx, _ly, right, bottom, fill, mode = rect_values(case, mutation)
            if mutation != "palette_call_missing":
                args = ((0, RED, 0) if mutation == "palette_args_are_not_red"
                        else (RED, 0, 0))
                calls.append(("palette", args))
            if mutation != "truncate_call_missing":
                calls.append(("truncate", ()))
            if mutation != "rect_call_missing":
                calls.append(("rect", rect_values(case, mutation)))
            if mutation == "rect_call_runs_twice":
                calls.append(("rect", rect_values(case, mutation)))
            esp = ESP_AFTER_RET
            if mutation == "ret_does_not_pop_the_word":
                esp = ENTRY_ESP
    for name in REGISTERS:
        if mutation == f"{name}_clobbered":
            registers[name] = 0
    below = bytearray(pattern(STACK_WINDOW, seed))
    if mutation != "saved_ebp_missing":
        below[SAVED_EBP:SAVED_EBP + 4] = dword(incoming["ebp"])
    if mutation != "saved_esi_missing":
        below[SAVED_ESI:SAVED_ESI + 4] = dword(incoming["esi"])
    if mutation != "saved_ecx_missing":
        below[SAVED_ECX:SAVED_ECX + 4] = dword(CONTROL)
    if good_kind and good_flags:
        if mutation != "colour_byte_not_stored":
            below[SAVED_ECX:SAVED_ECX + 4] = dword(
                (CONTROL & 0xFFFFFF00) | (colour & 0xFF))
        if mutation != "saved_ebx_missing":
            below[SAVED_EBX:SAVED_EBX + 4] = dword(incoming["ebx"])
        if mutation != "saved_edi_missing":
            below[SAVED_EDI:SAVED_EDI + 4] = dword(incoming["edi"])
        if mutation != "mode_word_missing":
            below[MODE_WORD:MODE_WORD + 4] = dword(mode)
        if mutation != "colour_word_missing":
            below[COLOUR_WORD:COLOUR_WORD + 4] = dword(fill)
        if mutation != "bottom_word_missing":
            below[BOTTOM_WORD:BOTTOM_WORD + 4] = dword(bottom)
        if mutation != "right_word_missing":
            below[RIGHT_WORD:RIGHT_WORD + 4] = dword(right)
        if mutation != "y_word_missing":
            below[Y_WORD:Y_WORD + 4] = dword(y)
        if mutation != "x_word_missing":
            below[X_WORD:X_WORD + 4] = dword(x)
        if mutation != "rect_return_missing":
            below[RECT_RETURN_WORD:RECT_RETURN_WORD + 4] = dword(RECT_RETURN)
    else:
        if not good_kind:
            if mutation != "exit_word_missing":
                below[SAVED_EBX:SAVED_EBX + 4] = dword(
                    0 if mutation == "exit_word_is_not_minus_one" else MASK)
            if mutation != "exit_return_missing":
                below[SAVED_EDI:SAVED_EDI + 4] = dword(EXIT_RETURN)
            if mutation != "text_word_missing":
                below[MODE_WORD:MODE_WORD + 4] = dword(
                    0 if mutation == "text_word_is_not_the_file_name"
                    else FILE_NAME)
            if mutation != "report_return_missing":
                below[COLOUR_WORD:COLOUR_WORD + 4] = dword(REPORT_RETURN)
    guard = bytearray(pattern(GUARD_SIZE, seed))
    if mutation == "guard_written":
        guard = bytearray(b"\x00" * 4) + guard[4:]
    above = bytearray(pattern(STACK_WINDOW, seed))
    above[0:4] = (dword(0) if mutation == "return_word_written"
                  else dword(emu.RET_MAGIC))
    return {"calls": tuple(calls), "registers": registers, "esp": esp,
            "control": control_image(case, mutation),
            "guard": bytes(guard), "below": bytes(below),
            "above": bytes(above)}


MUTATIONS = ("kind_test_is_missing", "kind_test_is_a_presence_test",
             "kind_compare_is_a_range_test", "line_is_plus_one",
             "address_call_missing", "report_call_missing", "exit_call_missing",
             "site_is_not_the_call_site", "exit_word_is_not_minus_one",
             "text_word_is_not_the_file_name", "exit_word_missing",
             "exit_return_missing", "text_word_missing",
             "report_return_missing", "saved_ebp_missing", "saved_esi_missing",
             "saved_ecx_missing", "saved_ebx_missing", "saved_edi_missing",
             "colour_byte_not_stored", "first_test_is_missing",
             "second_test_is_missing", "tests_are_or_ed",
             "flags_test_reads_other_word", "mode_pushed_is_not_five",
             "bottom_is_not_the_sum", "right_is_not_the_sum",
             "truncate_answer_is_ignored", "colour_pushed_is_not_the_byte",
             "rect_args_x_and_y_swapped", "palette_call_missing",
             "palette_args_are_not_red", "truncate_call_missing",
             "rect_call_missing", "rect_call_runs_twice",
             "rect_return_missing", "mode_word_missing", "colour_word_missing",
             "bottom_word_missing", "right_word_missing", "y_word_missing",
             "x_word_missing", "success_answer_is_zero",
             "refusal_answer_is_one", "final_ecx_is_not_the_bottom",
             "ret_does_not_pop_the_word", "eax_clobbered", "ebx_clobbered",
             "ecx_clobbered", "edx_clobbered", "esi_clobbered", "edi_clobbered",
             "ebp_clobbered", "control_written", "guard_written",
             "return_word_written")


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if key == "registers":
        for name in want:
            if got[name] != want[name]:
                return (f"{name}: got=0x{got[name]:08x} want=0x{want[name]:08x}")
        return "registers differ but no field does"
    if key == "calls":
        for index in range(min(len(got), len(want))):
            if got[index] != want[index]:
                return f"record {index}: got={got[index]!r} want={want[index]!r}"
        return f"got={len(got)} records want={len(want)}"
    if isinstance(got, int) and isinstance(want, int):
        return f"got=0x{got:08x} want=0x{want:08x}"
    if isinstance(got, bytes) and isinstance(want, bytes):
        for index in range(min(len(got), len(want))):
            if got[index] != want[index]:
                return (f"first difference at +0x{index:x}: got=0x{got[index]:02x} "
                        f"want=0x{want[index]:02x} (length {len(got)}/{len(want)})")
        return f"length got={len(got)} want={len(want)}"
    return f"got={got!r} want={want!r}"


class Rig:
    """One emulator running the entry with the three error-path callees hooked,
    the palette, truncation and rect stand-ins returning the case answers, and
    the control and the guard the case seeds."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        if bytes(machine.read(FUNC, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} does not carry the {len(STOCK)} body "
                             f"bytes the oracle rebuilds")
        self.mask_first = machine.r32(MASK_FIRST)
        self.mask_second = machine.r32(MASK_SECOND)
        self.calls = []
        self.exit_esp = 0
        self.colour = 0
        self.trunc = 0
        machine.hook(ADDRESS_CALL, self.on_address, 0)
        machine.hook(REPORT, self.on_report, 0)
        machine.hook(FATAL_EXIT, self.on_exit, 0)
        machine.hook(PALETTE, self.on_palette, 3)
        machine.hook(TRUNCATE, self.on_truncate, 0)
        machine.hook(RECT, self.on_rect, 6)

    def on_address(self, current):
        """FUN_00408090: four bytes that hand back the address their CALL left."""
        site = current.r32(current.mu.reg_read(UC_X86_REG_ESP))
        self.calls.append(("address", (site,)))
        return site

    def on_report(self, current):
        """FUN_00408a60: the file name, the call site and the line, and 0."""
        self.calls.append(("report", tuple(current.arg(index)
                                           for index in range(3))))
        return 0

    def on_exit(self, current):
        """FUN_00681e09: the fatal exit, which the real code does not pass."""
        self.exit_esp = current.mu.reg_read(UC_X86_REG_ESP)
        self.calls.append(("exit", (current.arg(0),)))
        raise Fatal(current.arg(0))

    def on_palette(self, current):
        """The palette lookup stand-in: three components, and the nearest colour."""
        self.calls.append(("palette", tuple(current.arg(index)
                                            for index in range(3))))
        return self.colour

    def on_truncate(self, current):
        """The truncation stand-in: the whole count of the scaled width."""
        self.calls.append(("truncate", ()))
        return self.trunc

    def on_rect(self, current):
        """The rect renderer stand-in: six words, and it cleans them."""
        self.calls.append(("rect", tuple(current.arg(index)
                                         for index in range(6))))
        return 0

    def run(self, case):
        """(the kind, the flags, the left, the top, the width units, the
        height, the scale, the palette colour, the truncation, the seed)."""
        machine = self.machine
        mu = machine.mu
        kind, flags, x, y, units, height, scale, colour, trunc, seed = case
        incoming = incoming_of(seed)
        self.calls = []
        self.exit_esp = 0
        self.colour = colour & MASK
        self.trunc = trunc & MASK
        mu.mem_write(CONTROL, pattern(CONTROL_SIZE, seed))
        machine.w32(CONTROL + KIND_WORD, kind)
        machine.w32(CONTROL + FLAGS, flags)
        machine.w32(CONTROL + X_FIELD, x)
        machine.w32(CONTROL + Y_FIELD, y)
        machine.w32(CONTROL + UNITS_FIELD, float_bits(units))
        machine.w32(CONTROL + HEIGHT, height)
        machine.w32(CONTROL + SCALE, float_bits(scale))
        machine.w32(CONTROL + METHOD, FUNC)
        mu.mem_write(GUARD, pattern(GUARD_SIZE, seed))
        mu.mem_write(ENTRY_ESP - STACK_WINDOW, pattern(STACK_WINDOW, seed))
        mu.mem_write(ENTRY_ESP, pattern(STACK_WINDOW, seed))
        ended = "return"
        try:
            machine.call(FUNC, limit=CALL_LIMIT, ecx=CONTROL,
                         edx=incoming["edx"],
                         regs=dict((name, incoming[name])
                                   for name in ENTRY_REGISTERS))
        except Fatal:
            ended = "exit"
        return {"calls": tuple(self.calls), "ended": ended,
                "registers": dict((name, mu.reg_read(REGISTER[name]))
                                  for name in REGISTERS),
                "esp": (self.exit_esp if ended == "exit" else
                        mu.reg_read(UC_X86_REG_ESP)),
                "control": bytes(mu.mem_read(CONTROL, CONTROL_SIZE)),
                "guard": bytes(mu.mem_read(GUARD, GUARD_SIZE)),
                "below": bytes(mu.mem_read(ENTRY_ESP - STACK_WINDOW,
                                           STACK_WINDOW)),
                "above": bytes(mu.mem_read(ENTRY_ESP, STACK_WINDOW))}


REGISTER = {"eax": UC_X86_REG_EAX, "ebx": UC_X86_REG_EBX, "ecx": UC_X86_REG_ECX,
            "edx": UC_X86_REG_EDX, "esi": UC_X86_REG_ESI, "edi": UC_X86_REG_EDI,
            "ebp": UC_X86_REG_EBP}


def check(exe, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rig = Rig(str(exe))
    rng = random.Random(seed)
    cases = list(fixed_cases(rig.mask_first, rig.mask_second))
    cases.extend(random_case(rng, rig.mask_first, rig.mask_second)
                 for _ in range(max(0, count - len(cases))))
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model(case, mutation, rig.mask_first, rig.mask_second)
        for key in want:
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} kind={case[0]} "
                        f"flags={case[1]:#x} left={case[2]:#x} top={case[3]:#x} "
                        f"{key}: {describe(key, got[key], want[key])}")
        if got["ended"] != "exit":
            eip = rig.machine.mu.reg_read(UC_X86_REG_EIP)
            if eip != emu.RET_MAGIC:
                return (f"case {number} FUN_{FUNC:08x} did not return: "
                        f"eip=0x{eip:08x}")
    return None


def fixed_cases(mask_first=1, mask_second=4):
    """Eight shapes: the draw with the typical values, the flags word missing
    either bit, zero geometry, negative geometry, a left equal to the truncation
    answer, and two kinds the entry turns away."""
    both = mask_first | mask_second
    return [(10, both, 3, 5, 2.5, 7, 1.0, 0x12345678, 40, 3),
            (10, mask_second, 3, 5, 1.0, 7, 1.0, 0x000000FF, 40, 5),
            (10, mask_first, 3, 5, 1.0, 7, 1.0, 0x000000FF, 40, 7),
            (10, both, 0, 0, 0.0, 0, 1.0, 0x00000000, 0, 11),
            (10, both, -1, -2, -1.5, 9, 0.5, 0xFFFFFF00, -30, 13),
            (10, both, 40, 5, 1.0, 7, 1.0, 0x000000FF, 40, 17),
            (9, both, 3, 5, 1.0, 7, 1.0, 0x12345678, 40, 19),
            (11, both, 3, 5, 1.0, 7, 1.0, 0x12345678, 40, 23)]


def random_case(rng, mask_first, mask_second):
    """A kind, the flags, the left, the top, the width units, the height, the
    scale, the palette colour, the truncation, and the seed."""
    both = mask_first | mask_second
    kind = rng.choice((10, 10, 10, 10, 0, 9, 11, MASK))
    flags = rng.choice((both, both, mask_first, mask_second, 0, MASK))
    x = rng.choice((0, 1, 3, -1, 0x100, rng.getrandbits(31))) & MASK
    y = rng.choice((0, 5, -2, 0x200, rng.getrandbits(31))) & MASK
    units = rng.choice((0.0, 1.0, 2.5, -1.5, 100.0, rng.random() * 64.0))
    height = rng.choice((0, 7, 9, -3, 0x40, rng.getrandbits(31))) & MASK
    scale = rng.choice((0.0, 0.5, 1.0, 2.5, rng.random() * 4.0))
    colour = rng.choice((0x000000FF, 0x12345678, 0xFFFFFF00,
                         rng.getrandbits(32))) & MASK
    trunc = rng.choice((0, 40, -30, rng.getrandbits(31))) & MASK
    return (kind, flags, x, y, units, height, scale, colour, trunc,
            rng.getrandbits(24))


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=300)
    parser.add_argument("--mutation-check", action="store_true")
    options = parser.parse_args()
    exe = options.exe or Path(os.environ.get("D2D_GAME_EXE", ""))
    if not exe or not Path(exe).is_file():
        raise SystemExit("pass --exe /path/to/game.exe (1.14d)")
    digest = hashlib.sha256(Path(exe).read_bytes()).hexdigest()
    if digest != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d (sha256 {digest})")
    message = check(exe, options.seed, options.count)
    if message:
        raise SystemExit(f"FAIL {message}")
    print(f"ok: {options.count} cases for FUN_{FUNC:08x} {NAME} "
          f"({len(fixed_cases())} of them fixed)")
    if options.mutation_check:
        for name in MUTATIONS:
            message = check(exe, options.seed, options.count, name)
            if message:
                print(f"caught FUN_{FUNC:08x}.{name}: {message}")
            else:
                print(f"MUTATION NOT CAUGHT: {name}")
                raise SystemExit(f"FUN_{FUNC:08x}.{name} is not caught")
        print(f"ok: {len(MUTATIONS)} mutations caught for FUN_{FUNC:08x}")


if __name__ == "__main__":
    main()