# SPDX-License-Identifier: GPL-3.0-or-later
"""The 0x54f430 unit type 2 make of game.exe 1.14d, against a model
transcribed from its disassembly.

Run: cd tools/emu && .venv/bin/python unit_type_2_make.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0054f430

`FUN_0054f430` (83 bytes, 0x54f430..0x54f482) is fastcall with a word in `EDX`
and four stack words, and gives nothing back.

    0054f430  PUSH EBP
    0054f431  MOV EBP,ESP
    0054f433  PUSH ESI
    0054f434  PUSH EDI
    0054f435  MOV ESI,EDX                    ; the guarded word
    0054f437  MOV EDI,ECX
    0054f439  CALL 0x0059d830                ; the class
    0054f43e  TEST ESI,ESI
    0054f440  JNZ 0x0054f461
    0054f442  PUSH 0x187                     ; the line
    0054f447  CALL 0x00408090                ; the call site
    0054f44c  PUSH EAX
    0054f44d  PUSH 0x6cc837                  ; the empty file name
    0054f452  CALL 0x00408a60                ; the diagnostic
    0054f457  ADD ESP,0xc
    0054f45a  PUSH -0x1
    0054f45c  CALL 0x00681e09                ; exit(-1)
    0054f461  MOV ECX,dword ptr [EBP + 0x10]
    0054f464  MOV EDX,dword ptr [EBP + 0xc]
    0054f467  PUSH 0x0
    0054f469  PUSH 0x0
    0054f46b  PUSH 0x1
    0054f46d  PUSH ESI
    0054f46e  PUSH EDI
    0054f46f  PUSH ECX
    0054f470  PUSH EDX
    0054f471  MOV EDX,EAX                    ; the class
    0054f473  MOV ECX,0x2                    ; the unit type
    0054f478  CALL 0x00555230                ; the server's unit maker
    0054f47d  POP EDI
    0054f47e  POP ESI
    0054f47f  POP EBP
    0054f480  RET 0x10

units.md documents `FUN_00555230` as the server's unit maker, fastcall with
`ECX` the type and `EDX` the class and `RET 0x1c`, which is the seven words
this entry pushes. `XrefsTo 0x54f430` on 2026-12-10 lists the one data
reference at `0x731d48`.

Every case runs game.exe's own code with the five callees hooked; no callee is
simulated. The class hook answers a value the case carries, so the model has to
carry it into `EDX` and into the unit maker's class word. The observables are
the ordered calls with their words, the seven registers, `ESP`, the 0x30 bytes
below the entry `ESP` and the 0x20 bytes at it. `--mutation-check` plants one
defect at a time in the model and requires each of them to be caught. Checks
game.exe only.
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

FUNC = 0x54F430
NAME = "unit_type_2_make"
GUARD = emu.HEAP + 0x40000                 # a stand-in for the EDX word
GUARD_SIZE = 0x20
TYPE = 2                                   # the unit type the maker is given
LINE = 0x187                               # the line the error path pushes
CLASS_GET = 0x59D830                       # the class the entry asks for
UNIT_MAKE = 0x555230                       # the server's unit maker, RET 0x1c
ADDRESS_CALL = 0x408090                    # FUN_00408090, hands back its call site
REPORT = 0x408A60                          # FUN_00408a60, the diagnostic
TEXT = 0x6CC837                            # DAT_006cc837, the empty file name
OTHER_TEXT = emu.HEAP + 0x80000            # a stand-in the model can claim instead
FATAL_EXIT = 0x681E09                      # FUN_00681e09, exit(-1)
ADDRESS_RETURN = 0x54F44C                  # the address FUN_00408090 hands back
REPORT_RETURN = 0x54F457                   # the address the diagnostic CALL left
EXIT_RETURN = 0x54F461                     # the address the exit CALL left
CLASS_RETURN = 0x54F43E                    # the address the class CALL left
UNIT_RETURN = 0x54F47D                     # the address the unit maker CALL left
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
STOCK = bytes.fromhex("558bec"             # PUSH EBP, MOV EBP,ESP
                      "56"                 # PUSH ESI
                      "57"                 # PUSH EDI
                      "8bf2"               # MOV ESI,EDX
                      "8bf9"               # MOV EDI,ECX
                      "e8f2e30400"         # CALL FUN_0059d830
                      "85f6"               # TEST ESI,ESI
                      "751f"               # JNZ 0x54f461
                      "6887010000"         # PUSH 0x187
                      "e8448cebff"         # CALL FUN_00408090
                      "50"                 # PUSH EAX
                      "6837c86c00"         # PUSH 0x6cc837
                      "e80996ebff"         # CALL FUN_00408a60
                      "83c40c"             # ADD ESP,0xc
                      "6aff"               # PUSH -0x1
                      "e8a8291300"         # CALL FUN_00681e09
                      "8b4d10"             # MOV ECX,[EBP+0x10]
                      "8b550c"             # MOV EDX,[EBP+0xc]
                      "6a00"               # PUSH 0x0
                      "6a00"               # PUSH 0x0
                      "6a01"               # PUSH 0x1
                      "56"                 # PUSH ESI
                      "57"                 # PUSH EDI
                      "51"                 # PUSH ECX
                      "52"                 # PUSH EDX
                      "8bd0"               # MOV EDX,EAX
                      "b902000000"         # MOV ECX,0x2
                      "e8b35d0000"         # CALL FUN_00555230
                      "5f"                 # POP EDI
                      "5e"                 # POP ESI
                      "5d"                 # POP EBP
                      "c21000")            # RET 0x10
assert len(STOCK) == 0x54F483 - FUNC, f"STOCK is {len(STOCK)} bytes"
MASK = 0xFFFFFFFF
CALL_LIMIT = 20000
STACK_WINDOW = 0x30
ENTRY_WINDOW = 0x20
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 20                   # the return word plus four words
ENTRY_EBP = ENTRY_ESP - 4                  # PUSH EBP; MOV EBP,ESP
ESP_AFTER_RET = ENTRY_ESP + 4 + 0x10       # RET 0x10 pops the return and four
ARG_FIRST = 4                              # ENTRY_ESP + 0x4, the unused word
ARG_SECOND = 8                             # ENTRY_ESP + 0x8, the maker's first
ARG_THIRD = 0xC                            # ENTRY_ESP + 0xC, its second
ARG_FOURTH = 0x10                          # ENTRY_ESP + 0x10, never read
UNIT_CALL_WORD = 0x04                      # ENTRY_ESP - 0x2c, the CALL's word
UNIT_W1 = 0x08                             # ENTRY_ESP - 0x28
UNIT_W2 = 0x0C                             # ENTRY_ESP - 0x24
UNIT_ECX_WORD = 0x10                       # ENTRY_ESP - 0x20, the incoming ECX
UNIT_ESI_WORD = 0x14                       # ENTRY_ESP - 0x1c, the incoming EDX
UNIT_ONE_WORD = 0x18                       # ENTRY_ESP - 0x18, the PUSH 0x1
UNIT_ZERO_WORD = 0x1C                      # ENTRY_ESP - 0x14
UNIT_LAST_ZERO = 0x20                      # ENTRY_ESP - 0x10, the first PUSH 0x0
SAVED_EDI = 0x24                           # ENTRY_ESP - 0xc, in window
SAVED_ESI = 0x28                           # ENTRY_ESP - 0x8, in window
SAVED_EBP = 0x2C                           # ENTRY_ESP - 0x4, in window
EXIT_WORD = 0x20                           # ENTRY_ESP - 0x10, the PUSH -0x1
EXIT_RET = 0x1C                            # ENTRY_ESP - 0x14, the exit CALL's word
TEXT_WORD = 0x18                           # ENTRY_ESP - 0x18, the file name
REPORT_RET = 0x14                          # ENTRY_ESP - 0x1c, the diagnostic's word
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
    """The registers the entry sees; ECX and EDX are both live here."""
    (guard, _, _, _, _, seed) = case
    low = seed & 0xFFFF
    return {"eax": 0x1A000000 + low, "ebx": 0x2B000000 + low,
            "ecx": 0x0C0C0000 + low, "edx": guard,
            "esi": 0x5E000000 + low, "edi": 0x6F000000 + low,
            "ebp": 0x2A2A0000 + low}


def answers_of(case):
    """The two values the class getter and the unit maker hand back."""
    (_, first, second, third, _, seed) = case
    rng = random.Random((first * 0xC9B7A3) ^ (second * 0x85EBCA7B)
                        ^ (third * 0x2545F491) ^ (seed * 0x9E3779B1) ^ 0x54F430)
    return {"class": rng.getrandbits(31) | 0x40000000,
            "unit": rng.getrandbits(31) | 0x40000000}


def text_of(mutation):
    return OTHER_TEXT if mutation == "text_is_not_empty" else TEXT


def runs_of(case, mutation):
    """Whether the EDX word is null, which runs the error path."""
    guard = case[0]
    if mutation == "guard_check_missing":
        return True
    if mutation == "guard_check_is_reversed":
        return guard == 0
    if mutation == "guard_check_is_not_zero":
        return guard != 1
    return guard != 0


def below_of(case, mutation):
    """The 0x30 bytes below the entry ESP: the saved registers and, once the
    body runs, the seven words the unit maker is given."""
    (_, _, first, second, _, seed) = case
    incoming = incoming_of(case)
    below = bytearray(pattern(STACK_WINDOW, seed))
    if mutation != "saved_edi_missing":
        below[SAVED_EDI:SAVED_EDI + 4] = dword(incoming["edi"])
    if mutation != "saved_esi_missing":
        below[SAVED_ESI:SAVED_ESI + 4] = dword(incoming["esi"])
    if mutation != "saved_ebp_missing":
        below[SAVED_EBP:SAVED_EBP + 4] = dword(incoming["ebp"])
    if runs_of(case, mutation):
        if mutation != "unit_call_word_missing":
            below[UNIT_CALL_WORD:UNIT_CALL_WORD + 4] = dword(UNIT_RETURN)
        if mutation == "unit_words_swapped":
            first, second = second, first
        if mutation != "unit_first_word_missing":
            below[UNIT_W1:UNIT_W1 + 4] = dword(first)
        if mutation != "unit_second_word_missing":
            below[UNIT_W2:UNIT_W2 + 4] = dword(second)
        if mutation != "unit_ecx_word_missing":
            below[UNIT_ECX_WORD:UNIT_ECX_WORD + 4] = dword(incoming["ecx"])
        if mutation != "unit_esi_word_missing":
            below[UNIT_ESI_WORD:UNIT_ESI_WORD + 4] = dword(incoming["edx"])
        one = 0 if mutation == "unit_one_word_is_not_one" else 1
        if mutation != "unit_one_word_missing":
            below[UNIT_ONE_WORD:UNIT_ONE_WORD + 4] = dword(one)
        if mutation != "unit_zero_word_missing":
            below[UNIT_ZERO_WORD:UNIT_ZERO_WORD + 4] = dword(0)
        if mutation != "unit_last_zero_missing":
            below[UNIT_LAST_ZERO:UNIT_LAST_ZERO + 4] = dword(0)
    else:
        if mutation != "report_return_missing":
            below[REPORT_RET:REPORT_RET + 4] = dword(REPORT_RETURN)
        if mutation != "text_word_missing":
            below[TEXT_WORD:TEXT_WORD + 4] = dword(text_of(mutation))
        if mutation != "exit_return_missing":
            below[EXIT_RET:EXIT_RET + 4] = dword(EXIT_RETURN)
        word = 0 if mutation == "exit_word_is_not_minus_one" else MASK
        if mutation != "exit_word_missing":
            below[EXIT_WORD:EXIT_WORD + 4] = dword(word)
    return bytes(below)


def above_of(case, mutation):
    """The 0x20 bytes at the entry ESP: the return word and the four words."""
    (_, first, second, third, fourth, seed) = case
    above = bytearray(pattern(ENTRY_WINDOW, seed))
    if mutation == "return_word_written":
        above[0:4] = dword(0)
    else:
        above[0:4] = dword(emu.RET_MAGIC)
    above[ARG_FIRST:ARG_FIRST + 4] = dword(first)
    above[ARG_SECOND:ARG_SECOND + 4] = dword(second)
    above[ARG_THIRD:ARG_THIRD + 4] = dword(third)
    above[ARG_FOURTH:ARG_FOURTH + 4] = dword(fourth)
    if mutation == "above_word_written":
        above[ENTRY_WINDOW - 4:ENTRY_WINDOW] = dword(0)
    return bytes(above)


def guard_of(case, mutation):
    """The guard buffer, which the entry must leave alone."""
    guard = pattern(GUARD_SIZE, case[5])
    if mutation == "guard_written":
        guard = b"\x00" * 4 + guard[4:]
    return bytes(guard)


def maker_words(case, answers, mutation):
    """The seven words the unit maker is called with, lowest address first."""
    (_, _, first, second, _, _) = case
    incoming = incoming_of(case)
    if mutation == "unit_words_swapped":
        first, second = second, first
    ecx_word = incoming["ecx"]
    if mutation == "unit_ecx_word_is_zero":
        ecx_word = 0
    esi_word = incoming["edx"]
    if mutation == "unit_esi_word_is_zero":
        esi_word = 0
    one = 0 if mutation == "unit_one_word_is_not_one" else 1
    kind = TYPE
    if mutation == "unit_type_is_not_two":
        kind = 3
    if mutation == "unit_type_is_zero":
        kind = 0
    return (kind, first, second, ecx_word, esi_word, one, 0)


def model(case, answers, mutation=None):
    """What the entry should leave: the calls, the registers, `ESP` and the two
    stack windows."""
    (_, _, _, _, _, _) = case
    incoming = incoming_of(case)
    registers = dict(incoming)
    runs = runs_of(case, mutation)
    calls = []
    if mutation != "class_call_missing":
        calls.append(("class", ()))       # the call runs before the guard test
    if runs:
        kind, first, second, ecx_word, esi_word, one, last_zero = maker_words(
            case, answers, mutation)
        if mutation != "unit_call_missing":
            calls.append(("unit", (kind, answers["class"],
                                   (first, second, ecx_word, esi_word,
                                    one, last_zero, 0))))
        registers["eax"] = answers["unit"]
        registers["ecx"] = kind
        registers["edx"] = answers["class"]
        if mutation == "eax_is_zero":
            registers["eax"] = 0
        if mutation == "ecx_is_not_the_type":
            registers["ecx"] = 0
        if mutation == "edx_is_not_the_class":
            registers["edx"] = incoming["edx"]
        esp = ENTRY_ESP + 4 if mutation == "esp_is_not_after_ret" \
            else ESP_AFTER_RET
        ended = "return"
    else:
        registers["eax"] = 0            # the diagnostic answers 0, then the exit
        registers["ebp"] = ENTRY_EBP    # MOV EBP,ESP and the path has no POP
        registers["esi"] = incoming["edx"]   # MOV ESI,EDX ran, and no POP ESI
        registers["edi"] = incoming["ecx"]   # MOV EDI,ECX ran, and no POP EDI
        if mutation != "address_call_missing":
            calls.append(("address", (ADDRESS_RETURN,)))
        if mutation != "report_call_missing":
            line = LINE + 1 if mutation == "line_is_plus_one" else LINE
            if mutation == "line_is_not_0x187":
                line = 0x1A0
            calls.append(("report", (text_of(mutation), ADDRESS_RETURN, line)))
        if mutation != "exit_call_missing":
            word = 0 if mutation == "exit_word_is_not_minus_one" else MASK
            calls.append(("exit", (word,)))
        esp = ENTRY_ESP - 0x14
        ended = "exit"

    for name in ("ebx", "esi", "edi", "ebp"):
        if mutation == f"{name}_clobbered":
            registers[name] = 0

    return {"calls": tuple(calls), "ended": ended, "registers": registers,
            "esp": esp, "below": below_of(case, mutation),
            "above": above_of(case, mutation), "guard": guard_of(case, mutation)}


def fixed_cases():
    """Five shapes: a guarded word and four that run the error path."""
    return [(GUARD, 0x11, 0x22, 0x33, 0x44, 1),
            (GUARD, 0, 0xFFFFFFFF, 0, 0, 2),
            (GUARD, 1, 2, 3, 4, 3),
            (0, 0x55, 0x66, 0x77, 0x88, 4),
            (0, 0, 0, 0, 0, 5)]


def random_case(rng):
    """The EDX word, the four stack words and the seed."""
    return (rng.choice((GUARD, GUARD, GUARD, 0)), rng.getrandbits(32),
            rng.getrandbits(32), rng.getrandbits(32), rng.getrandbits(32),
            rng.getrandbits(24))


MUTATIONS = ("guard_check_missing", "guard_check_is_reversed",
             "guard_check_is_not_zero", "class_call_missing",
             "unit_call_missing", "unit_type_is_not_two", "unit_type_is_zero",
             "unit_words_swapped", "unit_ecx_word_is_zero",
             "unit_esi_word_is_zero", "unit_one_word_is_not_one",
             "unit_call_word_missing", "unit_first_word_missing",
             "unit_second_word_missing", "unit_ecx_word_missing",
             "unit_esi_word_missing", "unit_one_word_missing",
             "unit_zero_word_missing", "unit_last_zero_missing",
             "address_call_missing", "report_call_missing", "exit_call_missing",
             "line_is_not_0x187", "line_is_plus_one", "text_is_not_empty",
             "exit_word_is_not_minus_one", "exit_word_missing",
             "exit_return_missing", "report_return_missing", "text_word_missing",
             "eax_is_zero", "ecx_is_not_the_type", "edx_is_not_the_class",
             "ebx_clobbered", "esi_clobbered", "edi_clobbered",
             "ebp_clobbered", "esp_is_not_after_ret", "above_word_written",
             "return_word_written", "guard_written")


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
    guard buffer the case seeds."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        if bytes(machine.read(FUNC, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} does not carry the {len(STOCK)} body "
                             f"bytes the oracle rebuilds")
        self.calls = []
        self.exit_esp = 0
        self.answers = {}
        machine.hook(CLASS_GET, self.on_class, 0)
        machine.hook(UNIT_MAKE, self.on_unit, 7)
        machine.hook(ADDRESS_CALL, self.on_address, 0)
        machine.hook(REPORT, self.on_report, 0)
        machine.hook(FATAL_EXIT, self.on_exit, 0)

    def on_class(self, current):
        """FUN_0059d830: no words, the class in EAX."""
        self.calls.append(("class", ()))
        return self.answers["class"]

    def on_unit(self, current):
        """FUN_00555230: ECX the type, EDX the class and seven stack words."""
        self.calls.append(("unit", (
            current.mu.reg_read(UC_X86_REG_ECX),
            current.mu.reg_read(UC_X86_REG_EDX),
            tuple(current.arg(index) for index in range(7)))))
        return self.answers["unit"]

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
        """(the EDX word, the four stack words, the seed)."""
        machine = self.machine
        mu = machine.mu
        incoming = incoming_of(case)
        self.calls = []
        self.exit_esp = 0
        self.answers = answers_of(case)
        mu.mem_write(GUARD, pattern(GUARD_SIZE, case[5]))
        mu.mem_write(ENTRY_ESP - STACK_WINDOW, pattern(STACK_WINDOW, case[5]))
        mu.mem_write(ENTRY_ESP, pattern(ENTRY_WINDOW, case[5]))
        ended = "return"
        try:
            machine.call(FUNC, case[1], case[2], case[3], case[4],
                         limit=CALL_LIMIT,
                         ecx=incoming["ecx"], edx=incoming["edx"],
                         regs=dict((name, incoming[name])
                                   for name in ENTRY_REGISTERS))
        except Fatal:
            ended = "exit"
        return {"calls": tuple(self.calls), "ended": ended,
                "registers": dict((name, mu.reg_read(REGISTER[name]))
                                  for name in REGISTERS),
                "esp": (self.exit_esp if ended == "exit" else
                        mu.reg_read(UC_X86_REG_ESP)),
                "below": bytes(mu.mem_read(ENTRY_ESP - STACK_WINDOW,
                                           STACK_WINDOW)),
                "above": bytes(mu.mem_read(ENTRY_ESP, ENTRY_WINDOW)),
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
                return (f"case {number} FUN_{FUNC:08x} guard=0x{case[0]:08x} "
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