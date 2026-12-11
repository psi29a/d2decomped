# SPDX-License-Identifier: GPL-3.0-or-later
"""The 0x508610 popup row append of game.exe 1.14d, against a model
transcribed from its disassembly.

Run: cd tools/emu && .venv/bin/python popup_row_add.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00508610

`FUN_00508610` (139 bytes, 0x508610..0x50869b) appends a row to the open
popup list. It loads the list pointer from DAT_0087e974, asserts the type tag
0xb (line 0x74) through the internal-error trio, and reads the row count at
+0x40. From eight rows up it answers 0. Below that it copies the cdecl row
source, 0x21 dwords, into the slot at +0x44 + count x 0x84 of the eight-entry
array, calls `set_font` (FUN_00502ef0) with ECX 1, calls the text width
helper FUN_00501820 on the same source, keeps +0x14 at the larger of the old
value and the width (signed), lifts the count by one, and stores the new count
x 20 at +0x18. It answers 1. Both epilogues end in RET 0x4.

    00508610  PUSH EBP
    00508611  MOV EBP,ESP
    00508613  PUSH EBX
    00508614  MOV EBX,dword ptr [0x0087e974] ; the open popup list
    0050861a  CMP dword ptr [EBX],0xb
    0050861d  JZ 0x0050863b
    0050861f  PUSH 0x74                     ; line 116
    00508621  CALL 0x00408090               ; hands back its call site
    00508626  PUSH EAX
    00508627  PUSH 0x6cc837                 ; the empty file name
    0050862c  CALL 0x00408a60               ; the diagnostic
    00508631  ADD ESP,0xc
    00508634  PUSH -0x1
    00508636  CALL 0x00681e09               ; the fatal exit
    0050863b  MOV EAX,dword ptr [EBX + 0x40] ; the row count
    0050863e  CMP EAX,0x8
    00508641  JL 0x0050864a
    00508643  XOR EAX,EAX                   ; full: answer 0
    00508645  POP EBX
    00508646  POP EBP
    00508647  RET 0x4
    0050864a  IMUL EAX,EAX,0x84             ; count x the row size
    00508650  PUSH ESI
    00508651  MOV ESI,dword ptr [EBP + 0x8] ; the row source
    00508654  PUSH EDI
    00508655  LEA EDI,[EAX + EBX*0x1 + 0x44]; the slot
    00508659  MOV ECX,0x21                  ; 33 dwords
    0050865e  MOVSD.REP ES:EDI,ESI
    00508660  MOV ECX,0x1
    00508665  CALL 0x00502ef0               ; set_font, Font16
    0050866a  MOV ECX,dword ptr [EBP + 0x8]
    0050866d  CALL 0x00501820               ; the text width of the source
    00508672  MOV ECX,dword ptr [EBX + 0x14]; the stored width
    00508675  CMP ECX,EAX
    00508677  POP EDI
    00508678  POP ESI
    00508679  JLE 0x0050867d
    0050867b  MOV EAX,ECX                   ; keep the larger, signed
    0050867d  ADD dword ptr [EBX + 0x40],0x1
    00508681  MOV dword ptr [EBX + 0x14],EAX
    00508684  MOV EAX,dword ptr [EBX + 0x40]
    00508687  LEA EAX,[EAX + EAX*0x4]       ; x 5
    0050868a  ADD EAX,EAX                   ; x 10
    0050868c  ADD EAX,EAX                   ; x 20
    0050868e  MOV dword ptr [EBX + 0x18],EAX
    00508691  MOV EAX,0x1
    00508696  POP EBX
    00508697  POP EBP
    00508698  RET 0x4

runtime-support.md "The internal-error path" describes the four-call sequence;
the oracle hooks the three callees and the exit hook raises, since the real
code does not pass it. d2win-messages.md records DAT_0087e974 as an open
popup list (type 0xb) with the siblings `FUN_005085c0` (open) and
`FUN_005086a0` (run the selected row); names.tsv holds `set_font`
(FUN_00502ef0, ECX the font id), and the width helper FUN_00501820 appears in
the `text_centre_x` row. `XrefsTo 0x508610` on 2026-12-11 lists no callers.
`Disasm 0x508610 0x5086a5` on 2026-12-11: the window reaches the next entry
at 0x5086a0; this function ends at 0x50869b, 139 bytes. `--mutation-check`
plants one defect at a time in the model and requires each of them to be
caught. Checks game.exe only.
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

FUNC = 0x508610
NAME = "popup_row_add"
ADDRESS_CALL = 0x408090                   # FUN_00408090, hands back its call site
REPORT = 0x408A60                         # FUN_00408a60, the diagnostic
FATAL_EXIT = 0x681E09                     # FUN_00681e09, exit(-1)
FILE_NAME = 0x6CC837                      # DAT_006cc837, the empty file name
SET_FONT = 0x502EF0                       # FUN_00502ef0, set_font (names.tsv)
WIDTH = 0x501820                          # FUN_00501820, the text width helper
POPUP_PTR = 0x87E974                      # DAT_0087e974, the open popup list
TAG = 0xB                                 # the popup list type
LINE = 0x74                               # line 116
SITE = 0x508626                           # the address the CALL at 0x508621 left
EXIT_RETURN = 0x50863B                    # the address the exit CALL left
REPORT_RETURN = 0x508631                  # the address the report CALL left
WIDTH_RETURN = 0x508672                   # the address the width CALL left
MAX_ROWS = 8                              # the array takes eight rows
ROW_SIZE = 0x84                           # 0x21 dwords per row
ARRAY_OFF = 0x44                          # the row array sits here
COUNT_OFF = 0x40                          # the row count
MAXW_OFF = 0x14                           # the stored width
SPAN_OFF = 0x18                           # count x 20
LIST = emu.HEAP + 0x300800                # the fake popup list object
LIST_SIZE = ARRAY_OFF + MAX_ROWS * ROW_SIZE
ROW = emu.HEAP + 0x301800                 # the row source bytes
GUARD = emu.HEAP + 0x40000                # the region past the array
GUARD_SIZE = 0x20
FATAL_ANSWER = 0                          # what the diagnostic leaves in EAX
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
STOCK = bytes.fromhex("55"                # PUSH EBP
                      "8bec"              # MOV EBP,ESP
                      "53"                # PUSH EBX
                      "8b1d74e98700"      # MOV EBX,[0x87e974]
                      "833b0b"            # CMP dword ptr [EBX],0xb
                      "741c"              # JZ 0x50863b
                      "6a74"              # PUSH 0x74
                      "e86afaefff"        # CALL 0x408090
                      "50"                # PUSH EAX
                      "6837c86c00"        # PUSH 0x6cc837
                      "e82f04f0ff"        # CALL 0x408a60
                      "83c40c"            # ADD ESP,0xc
                      "6aff"              # PUSH -0x1
                      "e8ce971700"        # CALL 0x681e09
                      "8b4340"            # MOV EAX,[EBX+0x40]
                      "83f808"            # CMP EAX,0x8
                      "7c07"              # JL 0x50864a
                      "33c0"              # XOR EAX,EAX
                      "5b"                # POP EBX
                      "5d"                # POP EBP
                      "c20400"            # RET 0x4
                      "69c084000000"      # IMUL EAX,EAX,0x84
                      "56"                # PUSH ESI
                      "8b7508"            # MOV ESI,[EBP+0x8]
                      "57"                # PUSH EDI
                      "8d7c1844"          # LEA EDI,[EAX+EBX+0x44]
                      "b921000000"        # MOV ECX,0x21
                      "f3a5"              # MOVSD.REP ES:EDI,ESI
                      "b901000000"        # MOV ECX,0x1
                      "e886a8ffff"        # CALL 0x502ef0
                      "8b4d08"            # MOV ECX,[EBP+0x8]
                      "e8ae91ffff"        # CALL 0x501820
                      "8b4b14"            # MOV ECX,[EBX+0x14]
                      "3bc8"              # CMP ECX,EAX
                      "5f"                # POP EDI
                      "5e"                # POP ESI
                      "7e02"              # JLE 0x50867d
                      "8bc1"              # MOV EAX,ECX
                      "83434001"          # ADD dword ptr [EBX+0x40],0x1
                      "894314"            # MOV dword ptr [EBX+0x14],EAX
                      "8b4340"            # MOV EAX,[EBX+0x40]
                      "8d0480"            # LEA EAX,[EAX+EAX*0x4]
                      "03c0"              # ADD EAX,EAX
                      "03c0"              # ADD EAX,EAX
                      "894318"            # MOV dword ptr [EBX+0x18],EAX
                      "b801000000"        # MOV EAX,0x1
                      "5b"                # POP EBX
                      "5d"                # POP EBP
                      "c20400")           # RET 0x4
assert len(STOCK) == 0x50869B - FUNC, f"STOCK is {len(STOCK)} bytes"
MASK = 0xFFFFFFFF
SIGN_BIT = 0x80000000
CALL_LIMIT = 20000
STACK_WINDOW = 0x40                       # the fatal path reaches 0x18 below
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 8                   # the return word and the one argument
ESP_AFTER_RET = ENTRY_ESP + 8             # RET 0x4 pops the return word and the argument
EXIT_ESP = ENTRY_ESP - 0x10               # the frame plus one word, the exit has not popped
SAVED_EBP = 0x3C                          # ENTRY_ESP - 0x4, the PUSH EBP
SAVED_EBX = 0x38                          # ENTRY_ESP - 0x8, the PUSH EBX
SAVED_ESI = 0x34                          # ENTRY_ESP - 0xC, the append PUSH ESI
SAVED_EDI = 0x30                          # ENTRY_ESP - 0x10, the append PUSH EDI
WIDTH_RETURN_WORD = 0x2C                  # ENTRY_ESP - 0x14, the width CALL left
FATAL_EXIT_WORD = 0x34                    # ENTRY_ESP - 0xC, the PUSH -1 (over the line)
FATAL_EXIT_RETURN_WORD = 0x30             # ENTRY_ESP - 0x10, the exit CALL left
FATAL_TEXT_WORD = 0x2C                    # ENTRY_ESP - 0x14, the file name word
FATAL_REPORT_RETURN_WORD = 0x28           # ENTRY_ESP - 0x18, the report CALL left
ARG0_WORD = 0x04                          # ENTRY_ESP + 0x4, the row source
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")
ENTRY_REGISTERS = ("eax", "ebx", "esi", "edi", "ebp")   # what regs supplies


class Fatal(Exception):
    """Raised inside the FUN_00681e09 hook, which the real code does not pass."""


def pattern(size, seed):
    """Deterministic non-zero bytes, so a missed write shows up."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return struct.pack("<I", value & MASK)


def signed32(value):
    value &= MASK
    return value - (MASK + 1) if value & SIGN_BIT else value


def incoming_of(seed):
    """The seven registers the entry sees; the case sets none of them."""
    low = seed & 0xFFFF
    return {"eax": 0x1A000000 + low, "ebx": 0x2B000000 + low,
            "ecx": 0x0C0C0000 + low, "edx": 0x99990000 + low,
            "esi": 0x5E000000 + low, "edi": 0x6F000000 + low,
            "ebp": 0x7FFE0000 + low}


def line_of(mutation):
    return LINE + 1 if mutation == "line_is_plus_one" else LINE


def put(image_list, image_guard, addr, data):
    """Write data at addr, splitting it across the list and the guard."""
    for index, byte in enumerate(data):
        position = addr + index
        if LIST <= position < LIST + LIST_SIZE:
            image_list[position - LIST] = byte
        elif LIST + LIST_SIZE <= position < LIST + LIST_SIZE + GUARD_SIZE:
            image_guard[position - LIST - LIST_SIZE] = byte


def model(case, mutation=None):
    """What the entry should leave: the seven registers, `ESP`, the calls it
    makes, the list image, the row source, the guard and the two stack windows."""
    tag, count, old_max, width, row, seed = case
    incoming = incoming_of(seed)
    registers = dict(incoming)
    calls = []
    fatal = tag != TAG
    if mutation == "tag_test_is_missing":
        fatal = False
    elif mutation == "tag_test_is_ne":
        fatal = tag == TAG
    list_image = bytearray(pattern(LIST_SIZE, seed))
    list_image[0:4] = dword(tag)
    list_image[MAXW_OFF:MAXW_OFF + 4] = dword(old_max)
    list_image[COUNT_OFF:COUNT_OFF + 4] = dword(count)
    guard = bytearray(pattern(GUARD_SIZE, seed))
    row_bytes = row
    if mutation == "row_source_written":
        row_bytes = bytearray(b"\x00" * 4) + row[4:]
    if fatal:
        registers["eax"] = FATAL_ANSWER   # the diagnostic answers 0, then the exit
        registers["ebx"] = LIST           # MOV EBX,[0x87e974] ran before the check
        registers["ebp"] = ENTRY_ESP - 4  # MOV EBP,ESP and the path has no POP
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
        full = count >= MAX_ROWS
        if mutation == "count_test_is_missing":
            full = False
        elif mutation == "count_test_is_gt":
            full = count > MAX_ROWS
        if full:
            registers["eax"] = 1 if mutation == "early_answer_is_one" else 0
            esp = ESP_AFTER_RET
        else:
            dest = LIST + ARRAY_OFF + count * ROW_SIZE
            src = row
            copy_len = ROW_SIZE
            if mutation == "copy_dword_count_is_0x22":
                src = row + pattern(8, seed ^ 0x77)
                copy_len = ROW_SIZE + 4
            elif mutation == "copy_dword_count_is_0x20":
                copy_len = ROW_SIZE - 4
            if mutation == "dest_is_slot_zero":
                dest = LIST + ARRAY_OFF
            elif mutation == "dest_offset_is_count_plus_one":
                dest = LIST + ARRAY_OFF + (count + 1) * ROW_SIZE
            put(list_image, guard, dest, src[:copy_len])
            if mutation != "set_font_call_missing":
                calls.append(("set_font",
                              (0 if mutation == "set_font_id_is_zero" else 1,)))
            if mutation != "width_call_missing":
                calls.append(("width",
                              (0 if mutation == "width_arg_is_not_the_row"
                               else ROW,)))
            keep_old = signed32(old_max) > signed32(width)
            if mutation == "width_answer_is_ignored":
                keep_old = True
            elif mutation == "max_is_always_the_width":
                keep_old = False
            elif mutation == "max_compare_is_unsigned":
                keep_old = (old_max & MASK) > (width & MASK)
            new_max = old_max if keep_old else width
            new_count = count
            if mutation != "count_increment_missing":
                new_count += 2 if mutation == "count_increment_is_two" else 1
            span = new_count * 20
            if mutation == "span_is_count_times_16":
                span = new_count * 16
            elif mutation == "span_read_before_increment":
                span = count * 20
            list_image[COUNT_OFF:COUNT_OFF + 4] = dword(new_count)
            list_image[MAXW_OFF:MAXW_OFF + 4] = dword(new_max)
            if mutation != "span_missing":
                list_image[SPAN_OFF:SPAN_OFF + 4] = dword(span)
            registers["eax"] = 0 if mutation == "append_answer_is_zero" else 1
            registers["ecx"] = 0 if mutation == "final_ecx_is_not_the_old_max" \
                else old_max
            esp = ENTRY_ESP + 4 if mutation == "ret_does_not_pop_the_arg" \
                else ESP_AFTER_RET
    for name in REGISTERS:
        if mutation == f"{name}_clobbered":
            registers[name] = 0
    below = bytearray(pattern(STACK_WINDOW, seed))
    if mutation != "saved_ebp_missing":
        below[SAVED_EBP:SAVED_EBP + 4] = dword(incoming["ebp"])
    if mutation != "saved_ebx_missing":
        below[SAVED_EBX:SAVED_EBX + 4] = dword(incoming["ebx"])
    if fatal:
        if mutation != "exit_word_missing":
            below[FATAL_EXIT_WORD:FATAL_EXIT_WORD + 4] = dword(
                0 if mutation == "exit_word_is_not_minus_one" else MASK)
        if mutation != "exit_return_missing":
            below[FATAL_EXIT_RETURN_WORD:FATAL_EXIT_RETURN_WORD + 4] = \
                dword(EXIT_RETURN)
        if mutation != "text_word_missing":
            below[FATAL_TEXT_WORD:FATAL_TEXT_WORD + 4] = dword(
                0 if mutation == "text_word_is_not_the_file_name"
                else FILE_NAME)
        if mutation != "report_return_missing":
            below[FATAL_REPORT_RETURN_WORD:FATAL_REPORT_RETURN_WORD + 4] = \
                dword(REPORT_RETURN)
    elif count < MAX_ROWS or mutation in ("count_test_is_missing",
                                          "count_test_is_gt"):
        if mutation != "saved_esi_missing":
            below[SAVED_ESI:SAVED_ESI + 4] = dword(incoming["esi"])
        if mutation != "saved_edi_missing":
            below[SAVED_EDI:SAVED_EDI + 4] = dword(incoming["edi"])
        if mutation != "width_return_word_missing":
            below[WIDTH_RETURN_WORD:WIDTH_RETURN_WORD + 4] = dword(WIDTH_RETURN)
    if mutation == "guard_written":
        guard = bytearray(b"\x00" * 4) + guard[4:]
    above = bytearray(pattern(STACK_WINDOW, seed))
    above[0:4] = (dword(0) if mutation == "return_word_written"
                  else dword(emu.RET_MAGIC))
    if mutation != "arg_word_missing":
        above[ARG0_WORD:ARG0_WORD + 4] = dword(ROW)
    return {"calls": tuple(calls), "registers": registers, "esp": esp,
            "list": bytes(list_image), "row": bytes(row_bytes),
            "guard": bytes(guard), "below": bytes(below),
            "above": bytes(above)}


MUTATIONS = ("tag_test_is_missing", "tag_test_is_ne", "line_is_plus_one",
             "address_call_missing", "report_call_missing", "exit_call_missing",
             "site_is_not_the_call_site", "exit_word_is_not_minus_one",
             "text_word_is_not_the_file_name", "exit_word_missing",
             "exit_return_missing", "text_word_missing",
             "report_return_missing", "saved_ebp_missing", "saved_ebx_missing",
             "count_test_is_missing", "count_test_is_gt", "early_answer_is_one",
             "append_answer_is_zero", "copy_dword_count_is_0x22",
             "copy_dword_count_is_0x20", "dest_is_slot_zero",
             "dest_offset_is_count_plus_one", "set_font_id_is_zero",
             "set_font_call_missing", "width_call_missing",
             "width_arg_is_not_the_row", "width_answer_is_ignored",
             "max_compare_is_unsigned", "max_is_always_the_width",
             "count_increment_missing", "count_increment_is_two",
             "span_is_count_times_16", "span_missing",
             "span_read_before_increment", "width_return_word_missing",
             "saved_esi_missing", "saved_edi_missing",
             "final_ecx_is_not_the_old_max", "ret_does_not_pop_the_arg",
             "arg_word_missing", "return_word_written",
             "eax_clobbered", "ebx_clobbered", "ecx_clobbered", "edx_clobbered",
             "esi_clobbered", "edi_clobbered", "ebp_clobbered",
             "guard_written", "row_source_written")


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
    """One emulator running the entry with the error-path callees and the two
    popup helpers hooked, and the list, the row source, the guard and the stack
    windows the case seeds."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        if bytes(machine.read(FUNC, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} does not carry the {len(STOCK)} body "
                             f"bytes the oracle rebuilds")
        self.calls = []
        self.exit_esp = 0
        self.width = 0
        machine.hook(ADDRESS_CALL, self.on_address, 0)
        machine.hook(REPORT, self.on_report, 0)
        machine.hook(FATAL_EXIT, self.on_exit, 0)
        machine.hook(SET_FONT, self.on_set_font, 0)
        machine.hook(WIDTH, self.on_width, 0)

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

    def on_set_font(self, current):
        """FUN_00502ef0: the font id in ECX, kept in DAT_0072dffc."""
        self.calls.append(("set_font", (current.mu.reg_read(UC_X86_REG_ECX),)))
        return 1

    def on_width(self, current):
        """FUN_00501820: the text width of the ECX string."""
        self.calls.append(("width", (current.mu.reg_read(UC_X86_REG_ECX),)))
        return self.width

    def run(self, case):
        """(the type tag, the row count, the stored width, the width answer,
        the row source bytes, the seed)."""
        machine = self.machine
        mu = machine.mu
        tag, count, old_max, width, row, seed = case
        incoming = incoming_of(seed)
        self.calls = []
        self.exit_esp = 0
        self.width = width
        mu.mem_write(LIST, pattern(LIST_SIZE, seed))
        machine.w32(LIST, tag)
        machine.w32(LIST + MAXW_OFF, old_max)
        machine.w32(LIST + COUNT_OFF, count)
        mu.mem_write(ROW, row)
        mu.mem_write(GUARD, pattern(GUARD_SIZE, seed))
        machine.w32(POPUP_PTR, LIST)
        mu.mem_write(ENTRY_ESP - STACK_WINDOW, pattern(STACK_WINDOW, seed))
        mu.mem_write(ENTRY_ESP, pattern(STACK_WINDOW, seed))
        ended = "return"
        try:
            machine.call(FUNC, ROW,
                         ecx=incoming["ecx"], edx=incoming["edx"],
                         regs=dict((name, incoming[name])
                                   for name in ENTRY_REGISTERS),
                         limit=CALL_LIMIT)
        except Fatal:
            ended = "exit"
        return {"calls": tuple(self.calls), "ended": ended,
                "registers": dict((name, mu.reg_read(REGISTER[name]))
                                  for name in REGISTERS),
                "esp": (self.exit_esp if ended == "exit" else
                        mu.reg_read(UC_X86_REG_ESP)),
                "list": bytes(mu.mem_read(LIST, LIST_SIZE)),
                "row": bytes(mu.mem_read(ROW, ROW_SIZE)),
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
    cases = list(fixed_cases())
    cases.extend(random_case(rng) for _ in range(max(0, count - len(cases))))
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model(case, mutation)
        for key in want:
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} tag={case[0]:#x} "
                        f"count={case[1]:#x} width={case[3]:#x} "
                        f"{key}: {describe(key, got[key], want[key])}")
        if got["ended"] != "exit":
            eip = rig.machine.mu.reg_read(UC_X86_REG_EIP)
            if eip != emu.RET_MAGIC:
                return (f"case {number} FUN_{FUNC:08x} did not return: "
                        f"eip=0x{eip:08x}")
    return None


def fixed_cases():
    """Seven shapes: an append whose width wins, an append whose stored width
    wins, the last slot with the guard past it, the full list, the fatal tag,
    a negative stored width, and an append whose two widths are equal."""
    return [(0xB, 3, 0x10, 0x40, pattern(ROW_SIZE, 31), 3),
            (0xB, 0, 0x80, 0x20, pattern(ROW_SIZE, 37), 5),
            (0xB, 7, 0x00, 0x55, pattern(ROW_SIZE, 41), 7),
            (0xB, 8, 0x10, 0x40, pattern(ROW_SIZE, 43), 11),
            (0xC, 2, 0x10, 0x40, pattern(ROW_SIZE, 47), 13),
            (0xB, 5, MASK - 5, 0x30, pattern(ROW_SIZE, 53), 17),
            (0xB, 1, 0x30, 0x30, pattern(ROW_SIZE, 59), 19)]


def random_case(rng):
    """A type tag, a row count, a stored width, a width answer, row source
    bytes and the seed."""
    tag = rng.choice((0xB, 0xB, 0xB, 0xB, rng.randrange(256)))
    count = rng.choice((0, 1, 2, 3, 4, 7, 8, 9, rng.randrange(10)))
    old_max = rng.choice((0, 1, 0x10, 0x40, MASK - 5, MASK - 1,
                          rng.randrange(0x100)))
    width = rng.choice((0, 1, 0x20, 0x55, MASK - 2, rng.randrange(0x100)))
    row = pattern(ROW_SIZE, rng.getrandbits(24))
    return (tag, count, old_max, width, row, rng.getrandbits(24))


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