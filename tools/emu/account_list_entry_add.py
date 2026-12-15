# SPDX-License-Identifier: GPL-3.0-or-later
"""The 0x5078a0 account list entry add of game.exe 1.14d, against a model
transcribed from its disassembly.

Run: cd tools/emu && .venv/bin/python account_list_entry_add.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_005078a0

`FUN_005078a0` (86 bytes, 0x5078a0..0x5078f5) is fastcall with a control in
`ECX` and a source string in `EDX`, takes no stack word and gives nothing back.

    005078a0  PUSH EBX
    005078a1  PUSH ESI
    005078a2  PUSH EDI
    005078a3  MOV EDI,ECX                    ; the control
    005078a5  CMP dword ptr [EDI],0xc        ; the kind tag
    005078a8  MOV EBX,EDX                    ; the source string
    005078aa  JZ 0x005078c8
    005078ac  PUSH 0x72                      ; the line
    005078ae  CALL 0x00408090                ; the call site
    005078b3  PUSH EAX
    005078b4  PUSH 0x6cc837                  ; the empty file name
    005078b9  CALL 0x00408a60                ; the diagnostic
    005078be  ADD ESP,0xc
    005078c1  PUSH -0x1
    005078c3  CALL 0x00681e09                ; exit(-1)
    005078c8  PUSH 0x0
    005078ca  PUSH 0x77                      ; the line
    005078cc  MOV EDX,0x6dd070               ; Src\\D2WinAccountList.cpp
    005078d1  MOV ECX,0x38                   ; the size
    005078d6  CALL 0x0040b380                ; the debug allocator
    005078db  PUSH 0x32                      ; the count
    005078dd  MOV ESI,EAX
    005078df  PUSH EBX                       ; the source
    005078e0  PUSH ESI                       ; the destination
    005078e1  CALL 0x00687330                ; _strncpy
    005078e6  MOV EAX,dword ptr [EDI + 0x40] ; the head so far
    005078e9  ADD ESP,0xc
    005078ec  MOV dword ptr [ESI + 0x34],EAX
    005078ef  MOV dword ptr [EDI + 0x40],ESI
    005078f2  POP EDI
    005078f3  POP ESI
    005078f4  POP EBX
    005078f5  RET

`Src\\D2WinAccountList.cpp` is the file `build/gaps/functions.tsv` gives this
row, and `account_list_destroy` (`FUN_00507af0`, frontier-ring.md) asserts the
same kind tag 0xc on the same control. collision.md documents
`FUN_0040b380(ECX = size, EDX = file, line, 0)` as the debug allocator and
chat.md documents `FUN_00687330` as the CRT `_strncpy`, which takes
destination, source and count. So the entry allocates a 0x38-byte block,
copies at most 0x32 bytes of the source into it and pushes it onto the head
list at the control's `+0x40`, keeping the previous head at the block's
`+0x34`.

The allocator and the copy are hooked, and the emu stub touches only `EAX`,
`ESP` and `EIP`, so `ECX` and `EDX` keep the values the entry set for them
across both calls. The model claims those two registers as the run shows them.
The observables are the ordered calls with their words, the seven registers,
`ESP`, the control, the block and the source, the 0x28 bytes below the entry
`ESP` and the 0x10 bytes at it. `--mutation-check` plants one defect at a time
in the model and requires each of them to be caught. Checks game.exe only.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_EBP,
                               UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EDI,
                               UC_X86_REG_ESI, UC_X86_REG_EIP, UC_X86_REG_ESP)

import emu

FUNC = 0x5078A0
NAME = "account_list_entry_add"
CONTROL = emu.HEAP + 0x10000                 # the control the case names
CONTROL_SIZE = 0x50                          # the words read and written
BLOCK = emu.HEAP + 0x20000                   # the block the allocator answers
BLOCK_SIZE = 0x38                            # the size the entry asks for
SOURCE = emu.HEAP + 0x30000                  # a stand-in for the EDX string
START_EBX = emu.HEAP + 0x50000               # the incoming EBX, distinct from EDX
SOURCE_SIZE = 0x40
HEAD = emu.HEAP + 0x40000                    # a stand-in for the head so far
HEAD_SIZE = 0x10
KIND = 0xc                                   # the control's kind tag
SIZE = 0x38                                  # the allocation size
COUNT = 0x32                                 # the _strncpy count
FILE_LINE = 0x77                             # the line the allocator is told
FILE_TAG = 0x6DD070                          # Src\D2WinAccountList.cpp
LINK = 0x34                                  # the block's next-entry slot
HEAD_SLOT = 0x40                             # the control's head slot
LINE = 0x72                                  # the line the error path pushes
ALLOC = 0x40B380                             # the debug allocator, two words
COPY = 0x687330                              # the CRT _strncpy
ADDRESS_CALL = 0x408090                      # FUN_00408090, hands back its call site
REPORT = 0x408A60                            # FUN_00408a60, the diagnostic
TEXT = 0x6CC837                              # DAT_006cc837, the empty file name
OTHER_TEXT = emu.HEAP + 0x80000              # a stand-in the model can claim instead
FATAL_EXIT = 0x681E09                        # FUN_00681e09, exit(-1)
ADDRESS_RETURN = 0x5078B3                    # the address FUN_00408090 hands back
REPORT_RETURN = 0x5078BE                     # the address the diagnostic CALL left
EXIT_RETURN = 0x5078C8                       # the address the exit CALL left
ALLOC_RETURN = 0x5078DB                      # the address the allocator CALL left
COPY_RETURN = 0x5078E6                       # the address the copy CALL left
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
STOCK = bytes.fromhex("53"                 # PUSH EBX
                      "56"                 # PUSH ESI
                      "57"                 # PUSH EDI
                      "8bf9"               # MOV EDI,ECX
                      "833f0c"             # CMP dword ptr [EDI],0xc
                      "8bda"               # MOV EBX,EDX
                      "741c"               # JZ 0x5078c8
                      "6a72"               # PUSH 0x72
                      "e8dd07f0ff"         # CALL FUN_00408090
                      "50"                 # PUSH EAX
                      "6837c86c00"         # PUSH 0x6cc837
                      "e8a211f0ff"         # CALL FUN_00408a60
                      "83c40c"             # ADD ESP,0xc
                      "6aff"               # PUSH -0x1
                      "e841a51700"         # CALL FUN_00681e09
                      "6a00"               # PUSH 0x0
                      "6a77"               # PUSH 0x77
                      "ba70d06d00"         # MOV EDX,0x6dd070
                      "b938000000"         # MOV ECX,0x38
                      "e8a53af0ff"         # CALL FUN_0040b380
                      "6a32"               # PUSH 0x32
                      "8bf0"               # MOV ESI,EAX
                      "53"                 # PUSH EBX
                      "56"                 # PUSH ESI
                      "e84afa1700"         # CALL FUN_00687330
                      "8b4740"             # MOV EAX,[EDI+0x40]
                      "83c40c"             # ADD ESP,0xc
                      "894634"             # MOV [ESI+0x34],EAX
                      "897740"             # MOV [EDI+0x40],ESI
                      "5f"                 # POP EDI
                      "5e"                 # POP ESI
                      "5b"                 # POP EBX
                      "c3")                # RET
assert len(STOCK) == 0x5078F6 - FUNC, f"STOCK is {len(STOCK)} bytes"
MASK = 0xFFFFFFFF
CALL_LIMIT = 20000
STACK_WINDOW = 0x28
ENTRY_WINDOW = 0x10
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 4                     # the return word, no stack word
ESP_AFTER_RET = ENTRY_ESP + 4               # RET pops the return word only
SAVED_EBX = 0x24                            # ENTRY_ESP - 0x4, in window
SAVED_ESI = 0x20                            # ENTRY_ESP - 0x8, in window
SAVED_EDI = 0x1C                            # ENTRY_ESP - 0xc, in window
EXIT_WORD = 0x18                            # ENTRY_ESP - 0x10, the PUSH -0x1
EXIT_RET = 0x14                             # ENTRY_ESP - 0x14, the exit CALL's word
TEXT_WORD = 0x10                            # ENTRY_ESP - 0x18, the file name
REPORT_RET = 0x0C                           # ENTRY_ESP - 0x1c, the diagnostic's word
COPY_COUNT = 0x18                           # ENTRY_ESP - 0x10, the PUSH 0x32
COPY_SOURCE = 0x14                          # ENTRY_ESP - 0x14, the PUSH EBX
COPY_DEST = 0x10                            # ENTRY_ESP - 0x18, the PUSH ESI
COPY_RET = 0x0C                             # ENTRY_ESP - 0x1c, the copy CALL's word
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")
ENTRY_REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")


class Fatal(Exception):
    """Raised inside the FUN_00681e09 hook, which the real code does not pass."""


def pattern(size, seed):
    """A block with no zero byte in it, so a written 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return (value & MASK).to_bytes(4, "little")


def incoming_of(case):
    """The registers the entry sees; ECX the control and EDX the source."""
    (_, _, seed) = case
    low = seed & 0xFFFF
    return {"eax": 0x1A000000 + low, "ebx": START_EBX, "ecx": CONTROL,
            "edx": SOURCE, "esi": 0x5E000000 + low, "edi": 0x6F000000 + low,
            "ebp": 0x2A2A0000 + low}


def answers_of(case):
    """The block the allocator hands back and the value the copy answers."""
    (_, _, seed) = case
    rng = random.Random(seed * 0x9E3779B1 ^ 0x5078A0)
    return {"alloc": BLOCK, "copy": rng.getrandbits(31) | 0x40000000}


def text_of(mutation):
    return OTHER_TEXT if mutation == "text_is_not_empty" else TEXT


def runs_of(case, mutation):
    """Whether the kind tag is 0xc, which runs the body."""
    kind = case[0]
    if mutation == "kind_check_missing":
        return True
    if mutation == "kind_check_is_reversed":
        return kind != KIND
    if mutation == "kind_check_is_not_zero":
        return kind != 0
    return kind == KIND


def below_of(case, mutation):
    """The 0x28 bytes below the entry ESP: the saved registers, the words the
    error path pushes and the words the copy is given. The allocator's two
    words and its return word sit in slots the copy overwrites."""
    (_, _, seed) = case
    incoming = incoming_of(case)
    below = bytearray(pattern(STACK_WINDOW, seed))
    if runs_of(case, mutation):
        if mutation != "saved_ebx_missing":
            below[SAVED_EBX:SAVED_EBX + 4] = dword(incoming["ebx"])
        if mutation != "saved_esi_missing":
            below[SAVED_ESI:SAVED_ESI + 4] = dword(incoming["esi"])
        if mutation != "saved_edi_missing":
            below[SAVED_EDI:SAVED_EDI + 4] = dword(incoming["edi"])
        count = COUNT
        if mutation == "copy_count_is_not_0x32":
            count = 0x33
        if mutation != "copy_count_word_missing":
            below[COPY_COUNT:COPY_COUNT + 4] = dword(count)
        source = incoming["edx"]          # MOV EBX,EDX copies EDX over EBX
        if mutation == "copy_source_is_not_ebx":
            source = 0
        if mutation != "copy_source_word_missing":
            below[COPY_SOURCE:COPY_SOURCE + 4] = dword(source)
        if mutation != "copy_dest_word_missing":
            below[COPY_DEST:COPY_DEST + 4] = dword(BLOCK)
        if mutation != "copy_return_missing":
            below[COPY_RET:COPY_RET + 4] = dword(COPY_RETURN)
    else:
        if mutation != "saved_ebx_missing":
            below[SAVED_EBX:SAVED_EBX + 4] = dword(incoming["ebx"])
        if mutation != "saved_esi_missing":
            below[SAVED_ESI:SAVED_ESI + 4] = dword(incoming["esi"])
        if mutation != "saved_edi_missing":
            below[SAVED_EDI:SAVED_EDI + 4] = dword(incoming["edi"])
        if mutation != "exit_return_missing":
            below[EXIT_RET:EXIT_RET + 4] = dword(EXIT_RETURN)
        if mutation != "text_word_missing":
            below[TEXT_WORD:TEXT_WORD + 4] = dword(text_of(mutation))
        if mutation != "report_return_missing":
            below[REPORT_RET:REPORT_RET + 4] = dword(REPORT_RETURN)
        word = 0 if mutation == "exit_word_is_not_minus_one" else MASK
        if mutation != "exit_word_missing":
            below[EXIT_WORD:EXIT_WORD + 4] = dword(word)
    return bytes(below)


def above_of(case, mutation):
    """The 0x10 bytes at the entry ESP: the return word and four words the
    entry takes no stack word from."""
    (_, _, seed) = case
    above = bytearray(pattern(ENTRY_WINDOW, seed))
    if mutation == "return_word_written":
        above[0:4] = dword(0)
    else:
        above[0:4] = dword(emu.RET_MAGIC)
    if mutation == "above_word_written":
        above[ENTRY_WINDOW - 4:ENTRY_WINDOW] = dword(0)
    return bytes(above)


def control_of(case, mutation, runs):
    """The control: the kind tag, the head slot the case carries and, once the
    body runs, the block the entry pushed onto it."""
    (kind, head, seed) = case
    block = bytearray(pattern(CONTROL_SIZE, seed))
    block[0:4] = dword(kind)
    block[HEAD_SLOT:HEAD_SLOT + 4] = dword(head)
    if runs and mutation != "control_head_not_written":
        block[HEAD_SLOT:HEAD_SLOT + 4] = dword(BLOCK)
    out = bytes(block)
    if mutation == "control_written":
        out = b"\x00" * 4 + out[4:]
    return out


def block_of(case, mutation):
    """The block: the previous head lands at +0x34 when the body runs."""
    (_, head, seed) = case
    block = bytearray(pattern(BLOCK_SIZE, seed))
    if runs_of(case, mutation) and mutation != "link_not_stored":
        value = 0 if mutation == "old_head_is_not_stored" else head
        block[LINK:LINK + 4] = dword(value)
    out = bytes(block)
    if mutation == "block_written":
        out = b"\x00" * 4 + out[4:]
    return out


def model(case, answers, mutation=None):
    """What the entry should leave: the calls, the registers, `ESP`, the three
    memory blocks and the two stack windows."""
    (_, _, _) = case
    incoming = incoming_of(case)
    registers = dict(incoming)
    calls = []
    if runs_of(case, mutation):
        size = SIZE
        if mutation == "alloc_size_is_not_0x38":
            size = 0x39
        tag = FILE_TAG
        if mutation == "alloc_tag_is_not_the_file":
            tag = OTHER_TEXT
        line = FILE_LINE
        if mutation == "alloc_line_word_is_not_0x77":
            line = 0x78
        count = COUNT
        if mutation == "copy_count_is_not_0x32":
            count = 0x33
        source = incoming["edx"]          # MOV EBX,EDX copies EDX over EBX
        if mutation == "copy_source_is_not_ebx":
            source = 0
        dest = BLOCK
        if mutation == "copy_dest_is_not_the_block":
            dest = HEAD
        first, second, third = dest, source, count
        if mutation == "copy_words_swapped":
            first, second = second, first
        zero = 0
        if mutation == "alloc_zero_word_is_not_zero":
            zero = 1
        if mutation != "alloc_call_missing":
            calls.append(("alloc", (size, tag, line, zero)))
        if mutation != "copy_call_missing":
            calls.append(("copy", (first, second, third)))
        head = case[1]
        if mutation == "head_not_read":
            head = 0
        registers["eax"] = head
        if mutation == "eax_is_zero":
            registers["eax"] = 0
        if mutation == "eax_is_not_the_old_head":
            registers["eax"] = answers["copy"]
        registers["ecx"] = size
        if mutation == "ecx_clobbered":
            registers["ecx"] = 0
        registers["edx"] = tag
        if mutation == "edx_clobbered":
            registers["edx"] = 0
        if mutation == "ebx_clobbered":
            registers["ebx"] = 0
        if mutation == "esi_clobbered":
            registers["esi"] = 0
        if mutation == "edi_clobbered":
            registers["edi"] = 0
        if mutation == "ebp_clobbered":
            registers["ebp"] = 0
        esp = ENTRY_ESP if mutation == "esp_is_not_after_ret" else ESP_AFTER_RET
        ended = "return"
    else:
        registers["eax"] = 0                # the diagnostic answers 0, then the exit
        registers["ebx"] = incoming["edx"]  # MOV EBX,EDX ran before the check
        registers["edi"] = incoming["ecx"]  # MOV EDI,ECX ran before the check
        line = LINE + 1 if mutation == "line_is_plus_one" else LINE
        if mutation == "line_is_not_0x72":
            line = 0x80
        if mutation != "address_call_missing":
            calls.append(("address", (ADDRESS_RETURN,)))
        if mutation != "report_call_missing":
            calls.append(("report", (text_of(mutation), ADDRESS_RETURN, line)))
        if mutation != "exit_call_missing":
            word = 0 if mutation == "exit_word_is_not_minus_one" else MASK
            calls.append(("exit", (word,)))
        esp = ENTRY_ESP - 0x14
        ended = "exit"
    return {"calls": tuple(calls), "ended": ended, "registers": registers,
            "esp": esp, "control": control_of(case, mutation, runs_of(case, mutation)),
            "block": block_of(case, mutation), "source": source_of(case, mutation),
            "below": below_of(case, mutation), "above": above_of(case, mutation)}


def source_of(case, mutation):
    """The source string, which the entry only hands on."""
    (_, _, seed) = case
    out = bytearray(pattern(SOURCE_SIZE, seed))
    if mutation == "source_written":
        out = b"\x00" * 4 + out[4:]
    return bytes(out)


MUTATIONS = ("kind_check_missing", "kind_check_is_reversed",
             "kind_check_is_not_zero", "line_is_not_0x72", "line_is_plus_one",
             "text_is_not_empty", "exit_word_is_not_minus_one",
             "exit_word_missing", "address_call_missing", "report_call_missing",
             "exit_call_missing", "exit_return_missing", "report_return_missing",
             "text_word_missing", "alloc_call_missing",
             "alloc_size_is_not_0x38", "alloc_tag_is_not_the_file",
             "alloc_line_word_is_not_0x77", "alloc_zero_word_is_not_zero",
             "copy_call_missing", "copy_count_is_not_0x32",
             "copy_count_word_missing", "copy_source_is_not_ebx",
             "copy_source_word_missing", "copy_dest_is_not_the_block",
             "copy_dest_word_missing", "copy_words_swapped",
             "copy_return_missing", "link_not_stored", "old_head_is_not_stored",
             "head_not_read", "control_written", "block_written",
             "source_written", "control_head_not_written", "eax_is_zero", "eax_is_not_the_old_head",
             "ecx_clobbered", "edx_clobbered", "ebx_clobbered", "esi_clobbered",
             "edi_clobbered", "ebp_clobbered", "saved_ebx_missing",
             "saved_esi_missing", "saved_edi_missing", "esp_is_not_after_ret",
             "above_word_written", "return_word_written")


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if key == "registers":
        for name in want:
            if got[name] != want[name]:
                return (f"{name}: got=0x{got[name]:08x} want=0x{want[name]:08x}")
        return "registers differ but no field does"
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
    """One emulator running the entry with the five callees hooked and the
    control, the block and the source the case seeds."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        if bytes(machine.read(FUNC, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} does not carry the {len(STOCK)} body "
                             f"bytes the oracle rebuilds")
        self.calls = []
        self.exit_esp = 0
        self.answers = {}
        machine.hook(ALLOC, self.on_alloc, 2)
        machine.hook(COPY, self.on_copy, 0)
        machine.hook(ADDRESS_CALL, self.on_address, 0)
        machine.hook(REPORT, self.on_report, 0)
        machine.hook(FATAL_EXIT, self.on_exit, 0)

    def on_alloc(self, current):
        """FUN_0040b380: ECX the size, EDX the file and the line and a zero."""
        self.calls.append(("alloc", (
            current.mu.reg_read(UC_X86_REG_ECX),
            current.mu.reg_read(UC_X86_REG_EDX),
            current.arg(0), current.arg(1))))
        return self.answers["alloc"]

    def on_copy(self, current):
        """FUN_00687330: the destination, the source and the count."""
        self.calls.append(("copy", tuple(current.arg(index)
                                         for index in range(3))))
        return self.answers["copy"]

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

    def run(self, case):
        """(the kind tag, the head so far and the seed)."""
        machine = self.machine
        mu = machine.mu
        incoming = incoming_of(case)
        self.calls = []
        self.exit_esp = 0
        self.answers = answers_of(case)
        (_, _, seed) = case
        mu.mem_write(CONTROL, pattern(CONTROL_SIZE, seed))
        mu.mem_write(BLOCK, pattern(BLOCK_SIZE, seed))
        mu.mem_write(SOURCE, pattern(SOURCE_SIZE, seed))
        mu.mem_write(HEAD, pattern(HEAD_SIZE, seed))
        mu.mem_write(CONTROL, control_of(case, None, False))
        mu.mem_write(ENTRY_ESP - STACK_WINDOW, pattern(STACK_WINDOW, seed))
        mu.mem_write(ENTRY_ESP, pattern(ENTRY_WINDOW, seed))
        ended = "return"
        try:
            machine.call(FUNC, limit=CALL_LIMIT, ecx=incoming["ecx"],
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
                "block": bytes(mu.mem_read(BLOCK, BLOCK_SIZE)),
                "source": bytes(mu.mem_read(SOURCE, SOURCE_SIZE)),
                "below": bytes(mu.mem_read(ENTRY_ESP - STACK_WINDOW,
                                           STACK_WINDOW)),
                "above": bytes(mu.mem_read(ENTRY_ESP, ENTRY_WINDOW))}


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
        want = model(case, rig.answers, mutation)
        for key in want:
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} kind=0x{case[0]:x} "
                        f"{key}: {describe(key, got[key], want[key])}")
        eip = rig.machine.mu.reg_read(UC_X86_REG_EIP)
        if got["ended"] != "exit" and eip != emu.RET_MAGIC:
            return (f"case {number} FUN_{FUNC:08x} did not return: "
                    f"eip=0x{eip:08x}")
    return None


def fixed_cases():
    """Five shapes: the kind tag, three that do not match, and a null head."""
    return [(KIND, HEAD, 1), (KIND, 0, 2), (KIND, HEAD, 3),
            (0x1, HEAD, 4), (0xd, HEAD, 5)]


def random_case(rng):
    """The kind tag, the head, the source pointer and the seed."""
    return (rng.choice((KIND, KIND, KIND, rng.choice((0, 1, 0xb, 0xd, 0x72)))),
            rng.choice((HEAD, HEAD, 0)), rng.getrandbits(24))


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
    raise SystemExit(main())