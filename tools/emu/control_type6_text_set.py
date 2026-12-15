# SPDX-License-Identifier: GPL-3.0-or-later
"""The 0x500a20 control type 6 text store of game.exe 1.14d, against a model
transcribed from its disassembly.

Run: cd tools/emu && .venv/bin/python control_type6_text_set.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00500a20

`FUN_00500a20` (77 bytes, 0x500a20..0x500a6c) is fastcall on a control in
`ECX` with a word in `EDX` and two stack words. The control's first dword is a
kind tag; anything but 6 runs the internal error path at line `0x96`.

    00500a20  PUSH EBP
    00500a21  MOV EBP,ESP
    00500a23  PUSH ESI
    00500a24  MOV ESI,ECX                ; the control
    00500a26  CMP dword ptr [ESI],0x6    ; the kind tag
    00500a29  JZ 0x00500a4a
    00500a2b  PUSH 0x96                  ; the line
    00500a30  CALL 0x00408090            ; the call site
    00500a35  PUSH EAX
    00500a36  PUSH 0x6cc837              ; the empty file name
    00500a3b  CALL 0x00408a60            ; the diagnostic
    00500a40  ADD ESP,0xc
    00500a43  PUSH -0x1
    00500a45  CALL 0x00681e09            ; exit(-1)
    00500a4a  MOV EAX,dword ptr [EBP + 0xc]   ; the second stack word
    00500a4d  MOV ECX,dword ptr [EBP + 0x8]   ; the first stack word, a string id
    00500a50  MOV dword ptr [ESI + 0x60],EDX  ; the EDX word
    00500a53  MOV dword ptr [ESI + 0x264],EAX ; the second stack word
    00500a59  CALL 0x00524a30            ; the string of that id
    00500a5e  LEA ECX,[ESI + 0x64]
    00500a61  MOV EDX,EAX
    00500a63  CALL 0x005267e0            ; wide_copy(dst, src)
    00500a68  POP ESI
    00500a69  POP EBP
    00500a6a  RET 0x8

So `EDX` lands at `+0x60`, the second stack word at `+0x264`, and the text of
the first stack word's string id is wide-copied into `+0x64`. `FUN_00524a30` is
the string getter names.tsv describes at `0046a530` and `00430520`, and
`FUN_005267e0` is `wide_copy`. `XrefsTo 0x500a20` on 2026-12-10 lists no
reference.

Every case runs game.exe's own code with the five callees hooked; no callee is
simulated. The two answer hooks hand back values derived from the case, so the
model has to carry them into `EDX` and into the returned `EAX`. The observables
are the ordered calls with their words, the control block and a guard buffer,
the seven registers, `ESP`, the 0x20 bytes below the entry `ESP` and the 0x20
bytes at it. `--mutation-check` plants one defect at a time in the model and
requires each of them to be caught. Checks game.exe only.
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

FUNC = 0x500A20
NAME = "control_type6_text_set"
KIND = 6                                  # the tag the control must carry
LINE = 0x96                               # the line the error path pushes
ADDRESS_CALL = 0x408090                   # FUN_00408090, hands back its call site
REPORT = 0x408A60                         # FUN_00408a60, the diagnostic
TEXT = 0x6CC837                           # DAT_006cc837, the empty file name
OTHER_TEXT = emu.HEAP + 0x80000           # a stand-in the model can claim instead
FATAL_EXIT = 0x681E09                     # FUN_00681e09, exit(-1)
STRING_GET = 0x524A30                     # the string of a string id
WIDE_COPY = 0x5267E0                      # wide_copy: ECX dst, EDX src
SITE = 0x500A35                           # the address FUN_00408090 hands back
REPORT_RETURN = 0x500A40                  # the address the diagnostic CALL left
EXIT_RETURN = 0x500A4A                    # the address the exit CALL left
STRING_RETURN = 0x500A5E                  # the address the string CALL left
COPY_RETURN = 0x500A68                    # the address the wide_copy CALL left
CONTROL = emu.HEAP + 0x100000             # the control ECX names
CONTROL_SIZE = 0x300
GUARD = emu.HEAP + 0x40000                # a buffer the entry must not touch
GUARD_SIZE = 0x20
TAG_OFFSET = 0x0                          # the kind tag
HANDLE_OFFSET = 0x60                      # where EDX lands
TEXT_OFFSET = 0x64                        # where wide_copy writes
LAST_OFFSET = 0x264                       # where the second stack word lands
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
STOCK = bytes.fromhex("558bec"            # PUSH EBP, MOV EBP,ESP
                      "56"                # PUSH ESI
                      "8bf1"              # MOV ESI,ECX
                      "833e06"            # CMP dword ptr [ESI],0x6
                      "741f"              # JZ 0x500a4a
                      "6896000000"        # PUSH 0x96
                      "e85b76f0ff"        # CALL FUN_00408090
                      "50"                # PUSH EAX
                      "6837c86c00"        # PUSH 0x6cc837
                      "e82080f0ff"        # CALL FUN_00408a60
                      "83c40c"            # ADD ESP,0xc
                      "6aff"              # PUSH -0x1
                      "e8bf131800"        # CALL FUN_00681e09
                      "8b450c"            # MOV EAX,[EBP+0xc]
                      "8b4d08"            # MOV ECX,[EBP+0x8]
                      "895660"            # MOV [ESI+0x60],EDX
                      "898664020000"      # MOV [ESI+0x264],EAX
                      "e8d23f0200"        # CALL FUN_00524a30
                      "8d4e64"            # LEA ECX,[ESI+0x64]
                      "8bd0"              # MOV EDX,EAX
                      "e8785d0200"        # CALL FUN_005267e0
                      "5e"                # POP ESI
                      "5d"                # POP EBP
                      "c20800")           # RET 0x8
assert len(STOCK) == 0x500A6D - FUNC, f"STOCK is {len(STOCK)} bytes"
MASK = 0xFFFFFFFF
CALL_LIMIT = 20000
STACK_WINDOW = 0x20
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 12                  # the return word plus two words
ENTRY_EBP = ENTRY_ESP - 4                 # PUSH EBP; MOV EBP,ESP
ESP_AFTER_RET = ENTRY_ESP + 4 + 8         # RET 0x8 pops the return and two
ARG_STRING = 4                            # ENTRY_ESP + 0x4
ARG_LAST = 8                              # ENTRY_ESP + 0x8
SAVED_ESI = 0x18                          # ENTRY_ESP - 0x8, in window
SAVED_EBP = 0x1C                          # ENTRY_ESP - 0x4, in window
EXIT_WORD = 0x14                          # ENTRY_ESP - 0xc, the PUSH -0x1
EXIT_RET = 0x10                           # ENTRY_ESP - 0x10, the exit CALL's word
TEXT_WORD = 0x0C                          # ENTRY_ESP - 0x14, the file name
REPORT_RET = 0x08                         # ENTRY_ESP - 0x18, the diagnostic's word
CALL_WORD = 0x14                          # ENTRY_ESP - 0xc, the last CALL's word
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")
ENTRY_REGISTERS = ("eax", "ebx", "esi", "edi", "ebp")   # what regs supplies


class Fatal(Exception):
    """Raised inside the FUN_00681e09 hook, which the real code does not pass."""


def pattern(size, seed):
    """A block with no zero byte in it, so a written 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return (value & MASK).to_bytes(4, "little")


def incoming_of(case):
    """The registers the entry sees, ECX the control and EDX the EDX word."""
    (_, _, _, handle_word, seed) = case
    low = seed & 0xFFFF
    return {"eax": 0x1A000000 + low, "ebx": 0x2B000000 + low,
            "ecx": CONTROL, "edx": handle_word,
            "esi": 0x5E000000 + low, "edi": 0x6F000000 + low,
            "ebp": 0x2A2A0000 + low}


def answers_of(case):
    """The two values the string getter and wide_copy hand back."""
    (_, string_id, last_word, handle_word, seed) = case
    rng = random.Random((string_id * 0xC9B7A3) ^ (last_word * 0x85EBCA7B)
                        ^ (handle_word * 0x2545F491) ^ (seed * 0x9E3779B1))
    return {"string": emu.HEAP + rng.getrandbits(24),
            "copy": emu.HEAP + rng.getrandbits(24)}


def text_of(mutation):
    return OTHER_TEXT if mutation == "text_is_not_empty" else TEXT


def runs_of(case, mutation):
    """Whether the kind check lets the body run."""
    tag = case[0]
    if mutation == "kind_check_is_not_six":
        return tag != KIND + 1
    if mutation == "kind_check_is_reversed":
        return tag != KIND
    if mutation == "kind_check_missing":
        return True
    return tag == KIND


def control_of(case, mutation):
    """The control block with the two stores written where the body writes
    them, the EDX word first and the second stack word second."""
    (_, string_id, last_word, handle_word, seed) = case
    image = bytearray(pattern(CONTROL_SIZE, seed))
    image[TAG_OFFSET:TAG_OFFSET + 4] = dword(case[0])
    if runs_of(case, mutation):
        handle_at, last_at = HANDLE_OFFSET, LAST_OFFSET
        handle_value, last_value = handle_word, last_word
        if mutation == "handle_word_is_zero":
            handle_value = 0
        if mutation == "handle_word_is_arg1":
            handle_value = last_word
        if mutation == "handle_offset_is_text":
            handle_at = TEXT_OFFSET
        if mutation == "handle_offset_is_tag":
            handle_at = TAG_OFFSET
        if mutation == "last_word_is_arg0":
            last_value = string_id
        if mutation == "last_word_is_handle":
            last_value = handle_word
        if mutation == "last_offset_is_text":
            last_at = TEXT_OFFSET
        if mutation == "last_offset_is_tag":
            last_at = TAG_OFFSET
        if mutation == "stores_swapped":
            handle_at, last_at = LAST_OFFSET, HANDLE_OFFSET
        if mutation != "handle_store_missing":
            image[handle_at:handle_at + 4] = dword(handle_value)
        if mutation != "last_store_missing":
            image[last_at:last_at + 4] = dword(last_value)
    if mutation == "control_written":
        image = b"\x00" * 4 + image[4:]
    return bytes(image)


def below_of(case, mutation):
    """The 0x20 bytes below the entry ESP: the two saved registers and, on the
    error path, the words the internal error path pushes."""
    (_, _, _, _, seed) = case
    below = bytearray(pattern(STACK_WINDOW, seed))
    incoming = incoming_of(case)
    if runs_of(case, mutation):
        if mutation != "copy_word_missing":
            below[CALL_WORD:CALL_WORD + 4] = dword(
                STRING_RETURN if mutation == "copy_word_is_string_return"
                else COPY_RETURN)
        if mutation != "esi_saved_missing":
            below[SAVED_ESI:SAVED_ESI + 4] = dword(incoming["esi"])
        if mutation != "saved_ebp_missing":
            below[SAVED_EBP:SAVED_EBP + 4] = dword(incoming["ebp"])
        return bytes(below)
    if mutation != "report_return_missing":
        below[REPORT_RET:REPORT_RET + 4] = dword(REPORT_RETURN)
    if mutation != "text_word_missing":
        below[TEXT_WORD:TEXT_WORD + 4] = dword(text_of(mutation))
    if mutation != "exit_return_missing":
        below[EXIT_RET:EXIT_RET + 4] = dword(EXIT_RETURN)
    word = 0 if mutation == "exit_word_is_not_minus_one" else MASK
    if mutation != "exit_word_missing":
        below[EXIT_WORD:EXIT_WORD + 4] = dword(word)
    if mutation != "esi_saved_missing":
        below[SAVED_ESI:SAVED_ESI + 4] = dword(incoming["esi"])
    if mutation != "saved_ebp_missing":
        below[SAVED_EBP:SAVED_EBP + 4] = dword(incoming["ebp"])
    return bytes(below)


def above_of(case, mutation):
    """The 0x20 bytes at the entry ESP: the return word and the two words."""
    (_, string_id, last_word, _, seed) = case
    above = bytearray(pattern(STACK_WINDOW, seed))
    if mutation == "return_word_written":
        above[0:4] = dword(0)
    else:
        above[0:4] = dword(emu.RET_MAGIC)
    above[ARG_STRING:ARG_STRING + 4] = dword(string_id)
    above[ARG_LAST:ARG_LAST + 4] = dword(last_word)
    if mutation == "above_word_written":
        above[16:20] = dword(0)
    return bytes(above)


def guard_of(case, mutation):
    """The guard buffer, which the entry must leave alone."""
    guard = pattern(GUARD_SIZE, case[4])
    if mutation == "guard_written":
        guard = b"\x00" * 4 + guard[4:]
    return bytes(guard)


def model(case, answers, mutation=None):
    """What the entry should leave: the calls, the control, the registers,
    `ESP` and the two stack windows."""
    (_, string_id, _, handle_word, _) = case
    incoming = incoming_of(case)
    registers = dict(incoming)
    runs = runs_of(case, mutation)
    calls = []
    if runs:
        string_at = case[1]
        if mutation == "string_id_is_arg1":
            string_at = case[2]
        if mutation == "string_id_is_handle":
            string_at = handle_word
        dst = CONTROL + TEXT_OFFSET
        if mutation == "copy_dst_is_control":
            dst = CONTROL
        if mutation == "copy_dst_off_by_four":
            dst = CONTROL + TEXT_OFFSET + 4
        src = answers["string"]
        if mutation == "copy_src_is_control":
            src = CONTROL
        if mutation == "copy_before_string_get":
            calls.append(("copy", (dst, src)))
            calls.append(("string", (string_at,)))
        else:
            calls.append(("string", (string_at,)))
            if mutation != "copy_missing":
                calls.append(("copy", (dst, src)))
        registers["eax"] = answers["copy"]
        if mutation == "eax_is_zero":
            registers["eax"] = 0
        if mutation == "eax_is_the_string":
            registers["eax"] = answers["string"]
        registers["ecx"] = CONTROL + TEXT_OFFSET
        if mutation == "ecx_is_not_the_text":
            registers["ecx"] = CONTROL + HANDLE_OFFSET
        registers["edx"] = answers["string"]
        if mutation == "edx_is_not_the_control":
            registers["edx"] = CONTROL
        if mutation == "esp_is_not_after_ret":
            esp = ENTRY_ESP + 8
        else:
            esp = ESP_AFTER_RET
        ended = "return"
    else:
        registers["eax"] = 0            # the diagnostic answers 0, then the exit
        registers["ecx"] = CONTROL
        registers["esi"] = CONTROL      # MOV ESI,ECX ran before the check
        registers["ebp"] = ENTRY_EBP    # MOV EBP,ESP and the path has no POP
        if mutation != "address_call_missing":
            calls.append(("address", (SITE,)))
        if mutation != "report_call_missing":
            line = LINE + 1 if mutation == "line_is_plus_one" else LINE
            if mutation == "line_is_not_0x96":
                line = 0x97
            calls.append(("report", (text_of(mutation), SITE, line)))
        if mutation != "exit_call_missing":
            word = 0 if mutation == "exit_word_is_not_minus_one" else MASK
            calls.append(("exit", (word,)))
        esp = ENTRY_ESP - 0x10
        ended = "exit"

    for name in ("ebx", "esi", "edi", "ebp"):
        if mutation == f"{name}_clobbered":
            registers[name] = 0

    return {"calls": tuple(calls), "ended": ended,
            "control": control_of(case, mutation),
            "registers": registers, "esp": esp,
            "below": below_of(case, mutation), "above": above_of(case, mutation),
            "guard": guard_of(case, mutation)}


def fixed_cases():
    """Seven shapes: four tags of 6 and three that run the error path."""
    return [(6, 0x14B7, 0x22, 0x96, 1),
            (6, 0, 0xFFFFFFFF, 0, 2),
            (6, 1, 1, 1, 3),
            (6, 0x6CC837, 0x264, 0x60, 7),
            (5, 0x33, 0x44, 0x55, 4),
            (7, 0x7FFFFFFF, 0x80000000, 0x1234, 5),
            (0, 0, 0, 0, 6)]


def random_case(rng):
    """The tag, the two stack words, the EDX word and the seed."""
    return (rng.choice((KIND, KIND, KIND, rng.randrange(0, 16))),
            rng.getrandbits(32), rng.getrandbits(32), rng.getrandbits(32),
            rng.getrandbits(24))


MUTATIONS = ("kind_check_is_not_six", "kind_check_is_reversed",
             "kind_check_missing", "handle_store_missing", "last_store_missing",
             "handle_word_is_zero", "handle_word_is_arg1",
             "handle_offset_is_text", "handle_offset_is_tag",
             "last_word_is_arg0", "last_word_is_handle",
             "last_offset_is_text", "last_offset_is_tag", "stores_swapped",
             "string_id_is_arg1", "string_id_is_handle",
             "copy_dst_is_control", "copy_dst_off_by_four",
             "copy_src_is_control", "copy_missing", "copy_before_string_get",
             "copy_word_missing", "copy_word_is_string_return",
             "address_call_missing", "report_call_missing",
             "exit_call_missing", "line_is_not_0x96", "line_is_plus_one",
             "text_is_not_empty", "exit_word_is_not_minus_one",
             "exit_word_missing", "exit_return_missing", "report_return_missing",
             "text_word_missing", "esi_saved_missing", "saved_ebp_missing",
             "eax_is_zero", "eax_is_the_string", "ecx_is_not_the_text",
             "edx_is_not_the_control", "ebx_clobbered", "esi_clobbered",
             "edi_clobbered", "ebp_clobbered", "esp_is_not_after_ret",
             "above_word_written", "return_word_written", "control_written",
             "guard_written")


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
    control and the guard the case seeds."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        if bytes(machine.read(FUNC, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} does not carry the {len(STOCK)} body "
                             f"bytes the oracle rebuilds")
        self.calls = []
        self.exit_esp = 0
        machine.hook(ADDRESS_CALL, self.on_address, 0)
        machine.hook(REPORT, self.on_report, 0)
        machine.hook(FATAL_EXIT, self.on_exit, 0)
        machine.hook(STRING_GET, self.on_string, 0)
        machine.hook(WIDE_COPY, self.on_copy, 0)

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

    def on_string(self, current):
        """FUN_00524a30: ECX the string id, the answer in EAX."""
        self.calls.append(("string", (current.mu.reg_read(UC_X86_REG_ECX),)))
        return self.answers["string"]

    def on_copy(self, current):
        """FUN_005267e0: ECX dst, EDX src, and the answer in EAX."""
        self.calls.append(("copy", (current.mu.reg_read(UC_X86_REG_ECX),
                                    current.mu.reg_read(UC_X86_REG_EDX))))
        return self.answers["copy"]

    def run(self, case):
        """(the tag, the string id, the second stack word, the EDX word, the
        seed)."""
        machine = self.machine
        mu = machine.mu
        incoming = incoming_of(case)
        self.calls = []
        self.exit_esp = 0
        self.answers = answers_of(case)
        seed = bytearray(pattern(CONTROL_SIZE, case[4]))
        seed[TAG_OFFSET:TAG_OFFSET + 4] = dword(case[0])
        if runs_of(case, None):
            seed[HANDLE_OFFSET:HANDLE_OFFSET + 4] = dword(~case[3] & MASK)
            seed[LAST_OFFSET:LAST_OFFSET + 4] = dword(~case[2] & MASK)
        mu.mem_write(CONTROL, bytes(seed))
        mu.mem_write(GUARD, pattern(GUARD_SIZE, case[4]))
        mu.mem_write(ENTRY_ESP - STACK_WINDOW, pattern(STACK_WINDOW, case[4]))
        mu.mem_write(ENTRY_ESP, pattern(STACK_WINDOW, case[4]))
        ended = "return"
        try:
            machine.call(FUNC, case[1], case[2], limit=CALL_LIMIT,
                         ecx=incoming["ecx"], edx=incoming["edx"],
                         regs=dict((name, incoming[name])
                                   for name in ENTRY_REGISTERS))
        except Fatal:
            ended = "exit"
        return {"calls": tuple(self.calls), "ended": ended,
                "control": bytes(mu.mem_read(CONTROL, CONTROL_SIZE)),
                "registers": dict((name, mu.reg_read(REGISTER[name]))
                                  for name in REGISTERS),
                "esp": (self.exit_esp if ended == "exit" else
                        mu.reg_read(UC_X86_REG_ESP)),
                "below": bytes(mu.mem_read(ENTRY_ESP - STACK_WINDOW,
                                           STACK_WINDOW)),
                "above": bytes(mu.mem_read(ENTRY_ESP, STACK_WINDOW)),
                "guard": bytes(mu.mem_read(GUARD, GUARD_SIZE))}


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
                return (f"case {number} FUN_{FUNC:08x} tag={case[0]} "
                        f"{key}: {describe(key, got[key], want[key])}")
        eip = rig.machine.mu.reg_read(UC_X86_REG_EIP)
        if got["ended"] != "exit" and eip != emu.RET_MAGIC:
            return (f"case {number} FUN_{FUNC:08x} did not return: "
                    f"eip=0x{eip:08x}")
    return None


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