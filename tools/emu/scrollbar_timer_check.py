# SPDX-License-Identifier: GPL-3.0-or-later
"""The 0x4fd860 kind-8 control timer check of game.exe 1.14d, against a model
transcribed from its disassembly.

Run: cd tools/emu && .venv/bin/python scrollbar_timer_check.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_004fd860

`FUN_004fd860` (134 bytes, 0x4fd860..0x4fd8e6) is a thiscall on the control in
ECX with no stack words and a bare RET. It insists the control's kind is 8, then
requires the flags word at `+0x8` to carry the bit the dwords at 0x6ce268 and
0x6ce270 ask for (the entry tests 0x6ce270 first), reads GetTickCount through
`CALL [0x6cc260]`, turns both that tick and the stamp at `+0x44` into
thousandths with the 0x10624dd3 multiply-and-shift-6 pair, and takes the
difference mod 2^32. When the flags pass it answers 1 either way; the
unsigned difference above the interval at `+0x40` and a filled callback slot at
`+0x34` gate only the callback, which runs with the address of a stack word
holding the control (the callback cleans the word).

    004fd860  PUSH EBP
    004fd861  MOV EBP,ESP
    004fd863  SUB ESP,0x20
    004fd866  PUSH ESI
    004fd867  MOV ESI,ECX                   ; the control
    004fd869  CMP dword ptr [ESI],0x8
    004fd86c  JZ 0x004fd88a
    004fd86e  PUSH 0x52                     ; line 82
    004fd870  CALL 0x00408090               ; hands back its call site
    004fd875  PUSH EAX
    004fd876  PUSH 0x6cc837                 ; the empty file name
    004fd87b  CALL 0x00408a60               ; the diagnostic
    004fd880  ADD ESP,0xc
    004fd883  PUSH -0x1
    004fd885  CALL 0x00681e09               ; the fatal exit
    004fd88a  MOV EAX,dword ptr [ESI + 0x8] ; the flags
    004fd88d  TEST dword ptr [0x6ce270],EAX
    004fd893  JZ 0x004fd8df
    004fd895  TEST dword ptr [0x6ce268],EAX
    004fd89b  JZ 0x004fd8df
    004fd89d  PUSH EDI
    004fd89e  CALL dword ptr [0x6cc260]     ; GetTickCount
    004fd8a4  MOV ECX,EAX
    004fd8a6  MOV EAX,0x10624dd3
    004fd8ab  MUL dword ptr [ESI + 0x44]    ; the stamp, in thousandths
    004fd8ae  SHR EDX,0x6
    004fd8b1  MOV EDI,EDX
    004fd8b3  MOV EAX,0x10624dd3
    004fd8b8  MUL ECX
    004fd8ba  SHR EDX,0x6
    004fd8bd  SUB EDX,EDI                   ; the difference, mod 2^32
    004fd8bf  CMP EDX,dword ptr [ESI + 0x40]
    004fd8c2  POP EDI
    004fd8c3  JBE 0x004fd8d5                ; not due yet
    004fd8c5  MOV dword ptr [EBP - 0x20],ESI
    004fd8c8  MOV ESI,dword ptr [ESI + 0x34]
    004fd8cb  TEST ESI,ESI
    004fd8cd  JZ 0x004fd8d5
    004fd8cf  LEA EAX,[EBP - 0x20]
    004fd8d2  PUSH EAX
    004fd8d3  CALL ESI                     ; the callback cleans the word
    004fd8d5  MOV EAX,0x1
    004fd8da  POP ESI
    004fd8db  MOV ESP,EBP
    004fd8dd  POP EBP
    004fd8de  RET
    004fd8df  XOR EAX,EAX
    004fd8e1  POP ESI
    004fd8e2  MOV ESP,EBP
    004fd8e4  POP EBP
    004fd8e5  RET

runtime-support.md "The internal-error path" describes the four-call sequence;
the oracle hooks the three callees and the exit hook raises, since the real code
does not pass it. The kind 8 at `+0`, the flags at `+0x8` and the callback at
`+0x34` are the family's, as in the sibling scrollbar_reset, which takes the control itself in ECX;
the sibling scrollbar_method_run_callback takes a holder on the stack and reads
the control from the holder's first word. The two dwords at 0x6ce268 and 0x6ce270 come from the bit table
(bit-ops.md); the oracle reads their live values and folds them into the cases.
`XrefsTo 0x4fd860` on 2026-12-11 lists the one data reference at `0x4fda20` in
`FUN_004fd9d0`, the table the sibling scrollbar_method_run_callback names.
`Disasm 0x4fd860 0x4fd8e6` on 2026-12-11. `--mutation-check` plants one defect
at a time in the model and requires each of them to be caught. Checks game.exe
only.
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_EBP,
                               UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EDI,
                               UC_X86_REG_ESI, UC_X86_REG_EIP, UC_X86_REG_ESP)

import emu

FUNC = 0x4FD860
NAME = "scrollbar_timer_check"
ADDRESS_CALL = 0x408090                   # FUN_00408090, hands back its call site
REPORT = 0x408A60                         # FUN_00408a60, the diagnostic
FATAL_EXIT = 0x681E09                     # FUN_00681e09, exit(-1)
FILE_NAME = 0x6CC837                      # DAT_006cc837, the empty file name
TICK_IAT = 0x6CC260                       # the GetTickCount import slot
SITE = 0x4FD875                           # the address the CALL at 0x4fd870 left
REPORT_RETURN = 0x4FD880                  # the address the report CALL left
EXIT_RETURN = 0x4FD88A                    # the address the exit CALL left
TICK_RETURN = 0x4FD8A4                    # the address the tick CALL left
CALLBACK_RETURN = 0x4FD8D5                # the address the CALL ESI at 0x4fd8d3 left
LINE = 0x52                               # line 82
KIND = 8                                  # the control kind the entry insists on
KIND_WORD = 0                             # the control's kind word
FLAGS = 8                                 # the control's flags word
FLAGS_ALT = 0xC                           # a scaffold word the entry does not read
CALLBACK = 0x34                           # the callback slot inside a control
INTERVAL = 0x40                           # the thousandths the entry waits for
LAST = 0x44                               # the stamp of the last call
MASK_FIRST = 0x6CE270                     # the dword the entry tests first
MASK_SECOND = 0x6CE268                    # the dword the entry tests second
MAGIC = 0x10624DD3                        # the thousandths multiplier
SUCCESS = 1                               # what the entry answers on the tick half
REFUSAL = 0                               # what it answers when the flags turn it away
CALLBACK_ANSWER = 0x13579BDF              # what the callback stand-in answers
CALLBACK_SLOT = emu.STUB + 16 * 2000      # a stub slot no import takes
CONTROL = emu.HEAP + 0x100400             # the control the entry reads
CONTROL_SIZE = 0x150                      # the size this family allocates
GUARD = emu.HEAP + 0x40000                # a buffer the entry must not touch
GUARD_SIZE = 0x20
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
STOCK = bytes.fromhex("55"                # PUSH EBP
                      "8bec"              # MOV EBP,ESP
                      "83ec20"            # SUB ESP,0x20
                      "56"                # PUSH ESI
                      "8bf1"              # MOV ESI,ECX
                      "833e08"            # CMP dword ptr [ESI],0x8
                      "741c"              # JZ 0x4fd88a
                      "6a52"              # PUSH 0x52
                      "e81ba8f0ff"        # CALL 0x408090
                      "50"                # PUSH EAX
                      "6837c86c00"        # PUSH 0x6cc837
                      "e8e0b1f0ff"        # CALL 0x408a60
                      "83c40c"            # ADD ESP,0xc
                      "6aff"              # PUSH -0x1
                      "e87f451800"        # CALL 0x681e09
                      "8b4608"            # MOV EAX,[ESI+0x8]
                      "850570e26c00"      # TEST dword ptr [0x6ce270],EAX
                      "744a"              # JZ 0x4fd8df
                      "850568e26c00"      # TEST dword ptr [0x6ce268],EAX
                      "7442"              # JZ 0x4fd8df
                      "57"                # PUSH EDI
                      "ff1560c26c00"      # CALL dword ptr [0x6cc260]
                      "8bc8"              # MOV ECX,EAX
                      "b8d34d6210"        # MOV EAX,0x10624dd3
                      "f76644"            # MUL dword ptr [ESI+0x44]
                      "c1ea06"            # SHR EDX,0x6
                      "8bfa"              # MOV EDI,EDX
                      "b8d34d6210"        # MOV EAX,0x10624dd3
                      "f7e1"              # MUL ECX
                      "c1ea06"            # SHR EDX,0x6
                      "2bd7"              # SUB EDX,EDI
                      "3b5640"            # CMP EDX,[ESI+0x40]
                      "5f"                # POP EDI
                      "7610"              # JBE 0x4fd8d5
                      "8975e0"            # MOV [EBP-0x20],ESI
                      "8b7634"            # MOV ESI,[ESI+0x34]
                      "85f6"              # TEST ESI,ESI
                      "7406"              # JZ 0x4fd8d5
                      "8d45e0"            # LEA EAX,[EBP-0x20]
                      "50"                # PUSH EAX
                      "ffd6"              # CALL ESI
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
assert len(STOCK) == 0x4FD8E6 - FUNC, f"STOCK is {len(STOCK)} bytes"
MASK = 0xFFFFFFFF
SIGN_BIT = 0x80000000
CALL_LIMIT = 20000
STACK_WINDOW = 0x40                       # the fatal path reaches 0x38 below
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 4                   # the return word, no stack arguments
ESP_AFTER_RET = ENTRY_ESP + 4             # the bare RET pops the return word
EXIT_ESP = ENTRY_ESP - 0x30               # the frame plus four words, the exit has not popped
SAVED_EBP = 0x3C                          # ENTRY_ESP - 0x4, the PUSH EBP
SLOT_WORD = 0x1C                          # ENTRY_ESP - 0x24, [EBP-0x20] the control
SAVED_ESI = 0x18                          # ENTRY_ESP - 0x28, the PUSH ESI
WORD_2C = 0x14                            # ENTRY_ESP - 0x2C
WORD_30 = 0x10                            # ENTRY_ESP - 0x30
WORD_34 = 0x0C                            # ENTRY_ESP - 0x34
WORD_38 = 0x08                            # ENTRY_ESP - 0x38
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")
ENTRY_REGISTERS = ("eax", "ebx", "esi", "edi", "ebp")   # what regs supplies

# The tick stand-in reads the machine attribute the case sets; the import stub
# binds the handler at construction, so the override goes in before any Emu.
emu.Emu.w_GetTickCount = lambda machine: (machine.tick, 0)


class Fatal(Exception):
    """Raised inside the FUN_00681e09 hook, which the real code does not pass."""


def pattern(size, seed):
    """Deterministic non-zero bytes, so a missed write shows up."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return struct.pack("<I", value & MASK)


def signed(value):
    return value - (MASK + 1) if value & SIGN_BIT else value


def incoming_of(seed):
    """The seven registers the entry sees."""
    low = seed & 0xFFFF
    return {"eax": 0x1A000000 + low, "ebx": 0x2B000000 + low,
            "ecx": 0x0C0C0000 + low, "edx": 0x99990000 + low,
            "esi": 0x5E000000 + low, "edi": 0x6F000000 + low,
            "ebp": 0x7FFE0000 + low}


def kind_ok(case, mutation=None):
    """Whether the control's kind word carries the kind 8."""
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


def quotient(value, mutation=None):
    """The multiply-and-shift the entry runs: thousandths, mod 2^32."""
    shift = 37 if mutation == "quotient_shift_is_wrong" else 38
    return ((MAGIC * value) >> shift) & MASK


def elapsed(case, mutation=None):
    """The difference of the two thousandths counts, mod 2^32."""
    _kind, _flags, _alt, interval, last, tick, _has, _seed = case
    if mutation == "mul_uses_interval_slot":
        last = interval
    if mutation == "quotient_subtraction_is_reversed":
        return (quotient(last, mutation) - quotient(tick, mutation)) & MASK
    return (quotient(tick, mutation) - quotient(last, mutation)) & MASK


def fires(case, mutation=None, mask_first=0, mask_second=0):
    """Whether the entry then runs the callback: the difference is above the
    interval, read as unsigned."""
    if not (kind_ok(case, mutation)
            and flags_ok(case, mutation, mask_first, mask_second)):
        return False
    difference = elapsed(case, mutation)
    interval = case[3]
    if mutation == "interval_read_from_last_slot":
        interval = case[4]
    if mutation == "interval_compare_is_signed":
        return signed(difference) > signed(interval)
    if mutation == "interval_compare_is_reversed":
        return difference < interval
    return difference > interval


def control_image(case, mutation=None):
    """The control the case seeds, as the run leaves it in memory."""
    image = bytearray(pattern(CONTROL_SIZE, case[7]))
    image[KIND_WORD:KIND_WORD + 4] = dword(case[0])
    image[FLAGS:FLAGS + 4] = dword(case[1])
    if mutation != "flags_alt_word_missing":
        image[FLAGS_ALT:FLAGS_ALT + 4] = dword(case[2])
    image[CALLBACK:CALLBACK + 4] = dword(CALLBACK_SLOT if case[6] else 0)
    image[INTERVAL:INTERVAL + 4] = dword(case[3])
    image[LAST:LAST + 4] = dword(case[4])
    if mutation == "control_written":
        image = bytearray(b"\x00" * 4) + image[4:]
    return bytes(image)


def invoked(case, mutation=None, mask_first=0, mask_second=0):
    """Whether the entry then calls the callback: due, and the slot it reads is
    filled."""
    if not fires(case, mutation, mask_first, mask_second):
        return False
    if mutation == "callback_null_test_is_missing":
        return True
    if mutation == "callback_offset_is_wrong":
        return int.from_bytes(control_image(case)[0x30:0x34], "little") != 0
    return case[6]


def line_of(mutation):
    return LINE + 1 if mutation == "line_is_plus_one" else LINE


def model(case, mutation=None, mask_first=0, mask_second=0):
    """What the entry should leave: the seven registers, `ESP`, the calls it
    makes, the control, the guard and the two stack windows."""
    kind, flags, _alt, _interval, _last, tick, _has, seed = case
    incoming = incoming_of(seed)
    registers = dict(incoming)
    registers["ecx"] = CONTROL
    calls = []
    good_kind = kind_ok(case, mutation)
    good_flags = good_kind and flags_ok(case, mutation, mask_first, mask_second)
    goes = good_flags and invoked(case, mutation, mask_first, mask_second)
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
            esp = ESP_AFTER_RET
        else:
            registers["ecx"] = tick
            registers["edx"] = elapsed(case, mutation)
            registers["eax"] = (REFUSAL if mutation == "success_answer_is_zero"
                                else SUCCESS)
            if goes:
                first = (CONTROL if mutation == "callback_arg_is_not_the_control"
                         else ENTRY_ESP - 0x24)
                if mutation != "callback_arg_missing":
                    calls.append(("callback", (first,)))
                if mutation == "callback_runs_twice":
                    calls.append(("callback", (first,)))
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
    if good_kind:
        if good_flags:
            if fires(case, mutation, mask_first, mask_second):
                if mutation != "slot_word_missing":
                    below[SLOT_WORD:SLOT_WORD + 4] = dword(CONTROL)
            if goes:
                if mutation != "callback_arg_missing":
                    below[WORD_2C:WORD_2C + 4] = dword(
                        CONTROL if mutation == "callback_arg_is_not_the_control"
                        else ENTRY_ESP - 0x24)
                below[WORD_30:WORD_30 + 4] = dword(
                    CALLBACK_RETURN + 1
                    if mutation == "callback_call_site_is_wrong"
                    else CALLBACK_RETURN)
            else:
                if mutation != "edi_word_missing":
                    below[WORD_2C:WORD_2C + 4] = dword(incoming["edi"])
                if mutation != "tick_return_missing":
                    below[WORD_30:WORD_30 + 4] = dword(TICK_RETURN)
    else:
        if mutation != "exit_word_missing":
            below[WORD_2C:WORD_2C + 4] = dword(
                0 if mutation == "exit_word_is_not_minus_one" else MASK)
        if mutation != "exit_return_missing":
            below[WORD_30:WORD_30 + 4] = dword(EXIT_RETURN)
        if mutation != "text_word_missing":
            below[WORD_34:WORD_34 + 4] = dword(
                0 if mutation == "text_word_is_not_the_file_name" else FILE_NAME)
        if mutation != "report_return_missing":
            below[WORD_38:WORD_38 + 4] = dword(REPORT_RETURN)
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
             "first_test_is_missing", "second_test_is_missing",
             "tests_are_or_ed", "flags_test_reads_other_word",
             "flags_alt_word_missing", "mul_uses_interval_slot",
             "interval_read_from_last_slot", "quotient_shift_is_wrong",
             "quotient_subtraction_is_reversed", "interval_compare_is_signed",
             "interval_compare_is_reversed", "slot_word_missing",
             "callback_null_test_is_missing",
             "callback_offset_is_wrong", "callback_arg_is_not_the_control",
             "callback_arg_missing", "callback_runs_twice",
             "callback_call_site_is_wrong", "edi_word_missing",
             "tick_return_missing", "success_answer_is_zero",
             "refusal_answer_is_one", "ret_does_not_pop_the_word",
             "eax_clobbered", "ebx_clobbered", "ecx_clobbered", "edx_clobbered",
             "esi_clobbered", "edi_clobbered", "ebp_clobbered",
             "control_written", "guard_written", "return_word_written")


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
    a callback stand-in registered, the tick stand-in reading the case, and the
    control and the guard the case seeds."""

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
        machine.hook(ADDRESS_CALL, self.on_address, 0)
        machine.hook(REPORT, self.on_report, 0)
        machine.hook(FATAL_EXIT, self.on_exit, 0)
        if CALLBACK_SLOT in machine.slots:
            raise SystemExit(f"the stub slot 0x{CALLBACK_SLOT:x} is taken")
        machine.slots[CALLBACK_SLOT] = ("callback", self.on_callback)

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

    def on_callback(self, current):
        """The stand-in at +0x34: it takes the slot address and answers a word."""
        self.calls.append(("callback", (current.arg(0),)))
        return (CALLBACK_ANSWER, 1)

    def run(self, case):
        """(the kind, the flags, the scaffold word, the interval, the stamp,
        the tick, whether +0x34 is filled, the seed)."""
        machine = self.machine
        mu = machine.mu
        kind, flags, flags_alt, interval, last, tick, has_callback, seed = case
        incoming = incoming_of(seed)
        self.calls = []
        self.exit_esp = 0
        machine.tick = tick & MASK
        mu.mem_write(CONTROL, pattern(CONTROL_SIZE, seed))
        machine.w32(CONTROL + KIND_WORD, kind)
        machine.w32(CONTROL + FLAGS, flags)
        machine.w32(CONTROL + FLAGS_ALT, flags_alt)     # scaffold word, not a control field
        machine.w32(CONTROL + CALLBACK, CALLBACK_SLOT if has_callback else 0)
        machine.w32(CONTROL + INTERVAL, interval)
        machine.w32(CONTROL + LAST, last)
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
                        f"flags={case[1]:#x} interval={case[3]:#x} "
                        f"callback={case[6]} "
                        f"{key}: {describe(key, got[key], want[key])}")
        if got["ended"] != "exit":
            eip = rig.machine.mu.reg_read(UC_X86_REG_EIP)
            if eip != emu.RET_MAGIC:
                return (f"case {number} FUN_{FUNC:08x} did not return: "
                        f"eip=0x{eip:08x}")
    return None


def fixed_cases(mask_first=1, mask_second=4):
    """Seven shapes: the due check with a callback, due with an empty slot, the
    flags word missing either bit, the difference equal to the interval, a tick
    behind the stamp so the difference wraps, and a kind of 9."""
    both = mask_first | mask_second
    return [(8, both, 0, 0, 1000, 5000, True, 3),
            (8, both, 0, 0, 0, 5000, False, 5),
            (8, mask_second, 0, 0, 0, 5000, True, 7),
            (8, mask_first, 0, 0, 0, 5000, True, 11),
            (8, both, 0, 5, 0, 5000, True, 13),
            (8, both, 0, 1, 5000, 0, True, 17),
            (9, both, 0, 0, 0, 5000, True, 19)]


def random_case(rng, mask_first, mask_second):
    """A kind, the flags, the scaffold word, the interval, the stamp, the tick,
    whether +0x34 is filled, and the seed."""
    both = mask_first | mask_second
    kind = rng.choice((8, 8, 8, 8, 0, 7, 9, MASK))
    flags = rng.choice((both, both, mask_first, mask_second, 0, MASK))
    flags_alt = rng.choice((0, MASK, both))
    interval = rng.choice((0, 1, 5, 0x100, 0x10000, MASK))
    last = rng.choice((0, 1000, 5000, rng.getrandbits(32))) & MASK
    tick = rng.choice((0, 1000, 5000, rng.getrandbits(32),
                       (last + rng.getrandbits(24)) & MASK)) & MASK
    return (kind, flags, flags_alt, interval, last, tick,
            rng.choice((True, False)), rng.getrandbits(24))


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=300)
    parser.add_argument("--mutation-check", action="store_true")
    options = parser.parse_args()
    exe = options.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE") or os.environ.get("D2D_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if not exe.is_file():
        raise SystemExit("pass --exe /path/to/game.exe (1.14d)")
    digest = hashlib.sha256(Path(exe).read_bytes()).hexdigest()
    if digest != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d (sha256 {digest})")
    message = check(exe, options.seed, options.count)
    if message:
        raise SystemExit(f"FAIL {message}")
    print(f"ok: {max(options.count, len(fixed_cases()))} cases for FUN_{FUNC:08x} {NAME} "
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