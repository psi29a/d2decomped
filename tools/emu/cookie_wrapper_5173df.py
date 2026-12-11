# SPDX-License-Identifier: GPL-3.0-or-later
"""The 0x517874 cookie-guarded wrapper of game.exe 1.14d, against a model
transcribed from its disassembly.

Run: cd tools/emu && .venv/bin/python cookie_wrapper_5173df.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00517874

`FUN_00517874` (117 bytes, 0x517874..0x5178e9) is the third member of the
cookie-wrapper family (game-cookie-wrappers.md): the same 0x404-byte frame
with two 0x200-byte buffers and the cookie, the same `FUN_00517804` prepare
and the same indirect call at `0x6cc4ac`, but instead of a tail function it
runs the four-word report call at `0x6cc464` and branches on its answer: 4
answers 1, any other answer runs `FUN_005173df` and answers 0. The cookie
check is still the last call, so its answer is what the registers end with
and the 1/0 the branch picks is not observable after it.

    00517874  PUSH EBP
    00517875  MOV EBP,ESP
    00517877  SUB ESP,0x404
    0051787d  MOV EAX,dword ptr [0x00749de0]   ; the cookie
    00517882  XOR EAX,EBP
    00517884  MOV dword ptr [EBP - 0x4],EAX
    00517887  MOV ECX,dword ptr [EBP + 0x8]    ; the first stack word
    0051788a  PUSH 0x200
    0051788f  LEA EDX,[EBP - 0x204]            ; the second buffer
    00517895  CALL 0x00517804                  ; takes the count and returns with it
    0051789a  LEA EAX,[EBP + 0xc]              ; the address of the second stack word
    0051789d  PUSH EAX
    0051789e  LEA EAX,[EBP - 0x204]
    005178a4  PUSH EAX
    005178a5  LEA EAX,[EBP - 0x404]            ; the first buffer
    005178ab  PUSH EAX
    005178ac  CALL dword ptr [0x006cc4ac]
    005178b2  PUSH 0x2215
    005178b7  PUSH dword ptr [0x006cc848]      ; 0x6cc838, "Diablo 2.EXE"
    005178bd  LEA EAX,[EBP - 0x404]
    005178c3  PUSH EAX
    005178c4  PUSH 0x0
    005178c6  CALL dword ptr [0x006cc464]      ; the report: 0, buffer, word, const
    005178cc  CMP EAX,0x4
    005178cf  JNZ 0x005178d6
    005178d1  XOR EAX,EAX
    005178d3  INC EAX                          ; the 4 answer picks 1
    005178d4  JMP 0x005178dd
    005178d6  CALL 0x005173df                  ; the other answer runs it
    005178db  XOR EAX,EAX                      ; ... and picks 0
    005178dd  MOV ECX,dword ptr [EBP - 0x4]
    005178e0  XOR ECX,EBP
    005178e2  CALL 0x00681a48                  ; the cookie check
    005178e7  LEAVE
    005178e8  RET

The report call takes its four words with it (the hook pops them), the tail
call and the cookie check push their return words over the slot the constant
`0x2215` used, so that slot ends up holding `0x5178e7` on both paths. The
pointer at `0x6cc4ac` holds `0x303f78` and the one at `0x6cc464` holds
`0x303e48` in the file; the oracle stores its own stand-ins at both. `XrefsTo
0x517874` on 2026-12-11 lists no reference. `--mutation-check` plants one
defect at a time in the model and requires each of them to be caught. Checks
game.exe only.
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

FUNC = 0x517874
NAME = "cookie_wrapper_5173df"
COOKIE = 0x749DE0                           # DAT_00749de0, the stack cookie
PREPARE = 0x517804                          # FUN_00517804, RET 0x4 at 0x517868
INDIRECT_POINTER = 0x6CC4AC                 # the loader-filled pointer, file holds 0x303f78
REPORT_POINTER = 0x6CC464                   # the report pointer, file holds 0x303e48
FILE_WORD_POINTER = 0x6CC848                # holds 0x6cc838, the string "Diablo 2.EXE"
FILE_WORD = 0x6CC838                        # the word the report call pushes
TAIL = 0x5173DF                            # FUN_005173df, runs on the other answer
CHECK = 0x681A48                            # FUN_00681a48, the cookie check
INDIRECT_SLOT = emu.STUB + 16 * 2000        # the stand-in stored at 0x6cc4ac
REPORT_SLOT = emu.STUB + 16 * 2001          # the stand-in stored at 0x6cc464
PREPARE_COUNT = 0x200                       # the count handed to FUN_00517804
BUFFER = 0x200                              # each of the two buffers
REPORT_CONST = 0x2215                       # the constant the report call takes
REPORT_FOUR = 4                             # the answer that picks 1
PREPARE_RETURN = 0x51789A                   # the address the CALL at 0x517895 left
INDIRECT_RETURN = 0x5178B2                  # the address the CALL at 0x5178ac left
REPORT_RETURN = 0x5178CC                    # the address the CALL at 0x5178c6 left
TAIL_RETURN = 0x5178DB                      # the address the CALL at 0x5178d6 left
CHECK_RETURN = 0x5178E7                     # the address the CALL at 0x5178e2 left
CHECK_ANSWER = 0x7A5C3E10                   # what the cookie-check stand-in answers
ARG_COUNT = 2                               # the stack words the entry reads
GUARD = emu.HEAP + 0x40000                  # a buffer the entry must not touch
GUARD_SIZE = 0x20
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
STOCK = bytes.fromhex("55"                  # PUSH EBP
                      "8bec"                # MOV EBP,ESP
                      "81ec04040000"        # SUB ESP,0x404
                      "a1e09d7400"          # MOV EAX,[0x749de0]
                      "33c5"                # XOR EAX,EBP
                      "8945fc"              # MOV dword ptr [EBP-0x4],EAX
                      "8b4d08"              # MOV ECX,[EBP+0x8]
                      "6800020000"          # PUSH 0x200
                      "8d95fcfdffff"        # LEA EDX,[EBP-0x204]
                      "e86affffff"          # CALL 0x517804
                      "8d450c"              # LEA EAX,[EBP+0xc]
                      "50"                  # PUSH EAX
                      "8d85fcfdffff"        # LEA EAX,[EBP-0x204]
                      "50"                  # PUSH EAX
                      "8d85fcfbffff"        # LEA EAX,[EBP-0x404]
                      "50"                  # PUSH EAX
                      "ff15acc46c00"        # CALL dword ptr [0x6cc4ac]
                      "6815220000"          # PUSH 0x2215
                      "ff3548c86c00"        # PUSH dword ptr [0x6cc848]
                      "8d85fcfbffff"        # LEA EAX,[EBP-0x404]
                      "50"                  # PUSH EAX
                      "6a00"                # PUSH 0x0
                      "ff1564c46c00"        # CALL dword ptr [0x6cc464]
                      "83f804"              # CMP EAX,0x4
                      "7505"                # JNZ 0x5178d6
                      "33c0"                # XOR EAX,EAX
                      "40"                  # INC EAX
                      "eb07"                # JMP 0x5178dd
                      "e804fbffff"          # CALL 0x5173df
                      "33c0"                # XOR EAX,EAX
                      "8b4dfc"              # MOV ECX,[EBP-0x4]
                      "33cd"                # XOR ECX,EBP
                      "e861a11600"          # CALL 0x681a48
                      "c9"                  # LEAVE
                      "c3")                 # RET
assert len(STOCK) == 0x5178E9 - FUNC, f"STOCK is {len(STOCK)} bytes"
MASK = 0xFFFFFFFF
CALL_LIMIT = 20000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 4 * (1 + ARG_COUNT)   # the return word and the two arguments
ESP_AFTER_RET = ENTRY_ESP + 4               # the plain RET pops the return word
EBP_VALUE = ENTRY_ESP - 4                   # MOV EBP,ESP right after the PUSH
FIRST_BUFFER = EBP_VALUE - 0x404            # [EBP-0x404]
SECOND_BUFFER = EBP_VALUE - 0x204           # [EBP-0x204]
CALLER_WORD = EBP_VALUE + 0xC               # the address of the second argument
WIN_BASE = ENTRY_ESP - 0x430                # the frame plus the words below it
WIN_SIZE = 0x42C                            # up to ENTRY_ESP - 0x4
REPORT_RET = 0x14                           # WIN_BASE + 0x14, [EBP-0x418], the report site
REPORT_ZERO = 0x18                          # WIN_BASE + 0x18, [EBP-0x414], the pushed 0
REPORT_ARG1 = 0x1C                          # WIN_BASE + 0x1c, [EBP-0x410], the first buffer
REPORT_ARG2 = 0x20                          # WIN_BASE + 0x20, [EBP-0x40c], the file word
CONST_WORD = 0x24                           # WIN_BASE + 0x24, [EBP-0x408], 0x2215 then the
                                            # tail and check sites, the check last
FIRST = 0x28                                # WIN_BASE + 0x28, the first buffer
SECOND = 0x228                              # WIN_BASE + 0x228, the second buffer
CANARY = 0x428                              # WIN_BASE + 0x8, [EBP-0x4]
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")
ENTRY_REGISTERS = ("eax", "ebx", "esi", "edi", "ebp")   # what regs supplies


def pattern(size, seed):
    """Deterministic non-zero bytes, so a missed write shows up."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return struct.pack("<I", value & MASK)


def incoming_of(seed):
    """The seven registers the entry sees."""
    low = seed & 0xFFFF
    return {"eax": 0x1A000000 + low, "ebx": 0x2B000000 + low,
            "ecx": 0x0C0C0000 + low, "edx": 0x99990000 + low,
            "esi": 0x5E000000 + low, "edi": 0x6F000000 + low,
            "ebp": 0x7FFE0000 + low}


def tail_record(arg1, answer, mutation):
    """What the tail call sees: the stack word, the second buffer, the answer."""
    return ("tail", (
        SECOND_BUFFER if mutation == "tail_ecx_is_not_the_argument" else arg1,
        FIRST_BUFFER if mutation == "tail_edx_is_not_the_second_buffer"
        else SECOND_BUFFER,
        0 if mutation == "tail_eax_is_not_the_answer" else answer))


def model(case, mutation=None):
    """What the entry should leave: the seven registers, `ESP`, the calls it
    makes, the window it built, the guard and the stack above it."""
    arg1, arg2, cookie, answer, seed = case
    incoming = incoming_of(seed)
    registers = dict(incoming)
    registers["eax"] = CHECK_ANSWER
    registers["ecx"] = cookie
    registers["edx"] = SECOND_BUFFER
    if mutation == "ebp_is_not_popped":
        registers["ebp"] = EBP_VALUE
    calls = []
    if mutation != "prepare_call_missing":
        calls.append(("prepare", (
            0 if mutation == "prepare_ecx_is_not_the_argument" else arg1,
            FIRST_BUFFER if mutation == "prepare_edx_is_not_the_second_buffer"
            else SECOND_BUFFER,
            0x100 if mutation == "prepare_count_is_wrong" else PREPARE_COUNT)))
    if mutation != "indirect_call_missing":
        calls.append(("indirect", (
            SECOND_BUFFER if mutation == "indirect_arg1_is_not_the_second_buffer"
            else FIRST_BUFFER,
            FIRST_BUFFER if mutation == "indirect_arg2_is_not_the_first_buffer"
            else SECOND_BUFFER,
            ENTRY_ESP + 4 if mutation == "indirect_arg3_is_not_the_caller_word"
            else CALLER_WORD)))
    if mutation != "report_call_missing":
        calls.append(("report", (
            1 if mutation == "report_arg0_is_not_zero" else 0,
            SECOND_BUFFER if mutation == "report_arg1_is_not_the_first_buffer"
            else FIRST_BUFFER,
            0 if mutation == "report_arg2_is_not_the_file_word" else FILE_WORD,
            REPORT_CONST - 1 if mutation == "report_const_is_wrong"
            else REPORT_CONST)))
    if answer == REPORT_FOUR:
        if mutation == "tail_called_despite_four":
            calls.append(tail_record(arg1, answer, None))
    elif mutation != "tail_call_missing":
        calls.append(tail_record(arg1, answer, mutation))
    if mutation != "check_call_missing":
        calls.append(("check", (
            0 if mutation == "check_ecx_is_not_the_cookie" else cookie,)))
    esp = ESP_AFTER_RET
    if mutation == "ret_does_not_pop":
        esp = ENTRY_ESP
    for name in REGISTERS:
        if mutation == f"{name}_clobbered":
            registers[name] = 0
    # A call that leaves its words behind lands every later push lower: the
    # prepare's count one word, the indirect call's three words 0xc bytes.
    shift = 4 if mutation == "prepare_leaves_the_count" else (
        0x0C if mutation == "indirect_leaves_the_words" else 0)
    win = bytearray(pattern(WIN_SIZE, seed))
    if mutation != "report_call_site_missing":
        win[REPORT_RET - shift:REPORT_RET - shift + 4] = dword(
            0x5178CD if mutation == "report_call_site_is_wrong" else REPORT_RETURN)
    if mutation != "report_zero_word_missing":
        win[REPORT_ZERO - shift:REPORT_ZERO - shift + 4] = dword(0)
    if mutation != "report_arg1_word_missing":
        win[REPORT_ARG1 - shift:REPORT_ARG1 - shift + 4] = dword(FIRST_BUFFER)
    if mutation != "report_arg2_word_missing":
        win[REPORT_ARG2 - shift:REPORT_ARG2 - shift + 4] = dword(FILE_WORD)
    # The tail call and the cookie check push their return words over the
    # constant's slot, so that slot ends up holding the check's site.
    if mutation == "check_call_site_is_wrong":
        win[CONST_WORD - shift:CONST_WORD - shift + 4] = dword(0x5178DE)
    elif mutation != "check_call_site_missing":
        win[CONST_WORD - shift:CONST_WORD - shift + 4] = dword(CHECK_RETURN)
    canary = cookie ^ EBP_VALUE
    if mutation == "canary_is_the_cookie_alone":
        canary = cookie
    if mutation == "canary_is_xor_edx":
        canary = cookie ^ SECOND_BUFFER
    if mutation != "canary_missing":
        win[CANARY:CANARY + 4] = dword(canary)
    if mutation == "first_buffer_written":
        win[FIRST:FIRST + 4] = b"\x00" * 4
    guard = bytearray(pattern(GUARD_SIZE, seed))
    if mutation == "guard_written":
        guard = bytearray(b"\x00" * 4) + guard[4:]
    above = bytearray(pattern(0x10, seed))
    above[0:4] = (dword(0) if mutation == "return_word_written"
                  else dword(emu.RET_MAGIC))
    above[4:8] = dword(0 if mutation == "argument_words_cleared" else arg1)
    above[8:12] = dword(0 if mutation == "second_argument_cleared" else arg2)
    return {"calls": tuple(calls), "registers": registers, "esp": esp,
            "win": bytes(win), "guard": bytes(guard), "above": bytes(above)}


MUTATIONS = ("prepare_call_missing", "prepare_ecx_is_not_the_argument",
             "prepare_edx_is_not_the_second_buffer", "prepare_count_is_wrong",
             "prepare_leaves_the_count", "indirect_call_missing",
             "indirect_arg1_is_not_the_second_buffer",
             "indirect_arg2_is_not_the_first_buffer",
             "indirect_arg3_is_not_the_caller_word", "indirect_leaves_the_words",
             "report_call_missing", "report_arg0_is_not_zero",
             "report_arg1_is_not_the_first_buffer",
             "report_arg2_is_not_the_file_word", "report_const_is_wrong",
             "report_call_site_is_wrong", "report_call_site_missing",
             "report_zero_word_missing", "report_arg1_word_missing",
             "report_arg2_word_missing", "tail_call_missing",
             "tail_called_despite_four", "tail_ecx_is_not_the_argument",
             "tail_edx_is_not_the_second_buffer", "tail_eax_is_not_the_answer",
             "check_call_missing", "check_ecx_is_not_the_cookie",
             "check_call_site_is_wrong", "check_call_site_missing",
             "canary_is_the_cookie_alone", "canary_is_xor_edx", "canary_missing",
             "first_buffer_written", "guard_written", "ebp_is_not_popped",
             "ret_does_not_pop", "eax_clobbered", "ebx_clobbered",
             "ecx_clobbered", "edx_clobbered", "esi_clobbered", "edi_clobbered",
             "ebp_clobbered", "return_word_written", "argument_words_cleared",
             "second_argument_cleared")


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
    """One emulator running the entry with its five callees hooked, the
    stand-ins stored at the two loader-filled pointers, and the cookie and
    the guard the case seeds."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        if bytes(machine.read(FUNC, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} does not carry the {len(STOCK)} body "
                             f"bytes the oracle rebuilds")
        for slot in (INDIRECT_SLOT, REPORT_SLOT):
            if slot in machine.slots:
                raise SystemExit(f"the stub slot 0x{slot:x} is taken")
        self.calls = []
        self.answer = 0
        machine.hook(PREPARE, self.on_prepare, 1)
        machine.hook(TAIL, self.on_tail, 0)
        machine.hook(CHECK, self.on_check, 0)
        machine.slots[INDIRECT_SLOT] = ("indirect", self.on_indirect)
        machine.slots[REPORT_SLOT] = ("report", self.on_report)
        machine.w32(INDIRECT_POINTER, INDIRECT_SLOT)
        machine.w32(REPORT_POINTER, REPORT_SLOT)

    def on_prepare(self, current):
        """FUN_00517804: the word in ECX, a buffer in EDX and a count on the
        stack, which it takes with it."""
        self.calls.append(("prepare", (
            current.mu.reg_read(UC_X86_REG_ECX),
            current.mu.reg_read(UC_X86_REG_EDX), current.arg(0))))
        return 0

    def on_indirect(self, current):
        """The pointer at 0x6cc4ac: two buffers and the caller's word address."""
        self.calls.append(("indirect", tuple(current.arg(index)
                                             for index in range(3))))
        return (0, 3)

    def on_report(self, current):
        """The pointer at 0x6cc464: the zero, the first buffer, the file word
        and the constant; it answers the branch."""
        self.calls.append(("report", tuple(current.arg(index)
                                           for index in range(4))))
        return (self.answer, 4)

    def on_tail(self, current):
        """FUN_005173df: the stack word in ECX, the second buffer in EDX and
        the report answer in EAX."""
        self.calls.append(("tail", (
            current.mu.reg_read(UC_X86_REG_ECX),
            current.mu.reg_read(UC_X86_REG_EDX),
            current.mu.reg_read(UC_X86_REG_EAX))))
        return 0

    def on_check(self, current):
        """FUN_00681a48: the cookie, and a word."""
        self.calls.append(("check", (current.mu.reg_read(UC_X86_REG_ECX),)))
        return CHECK_ANSWER

    def run(self, case):
        """(the first stack word, the second, the cookie, the report answer,
        the seed)."""
        machine = self.machine
        mu = machine.mu
        arg1, arg2, cookie, answer, seed = case
        incoming = incoming_of(seed)
        self.calls = []
        self.answer = answer
        machine.w32(COOKIE, cookie)
        mu.mem_write(GUARD, pattern(GUARD_SIZE, seed))
        mu.mem_write(WIN_BASE, pattern(WIN_SIZE, seed))
        mu.mem_write(ENTRY_ESP, pattern(0x10, seed))
        machine.call(FUNC, arg1, arg2, limit=CALL_LIMIT,
                     ecx=incoming["ecx"], edx=incoming["edx"],
                     regs=dict((name, incoming[name]) for name in ENTRY_REGISTERS))
        return {"calls": tuple(self.calls), "ended": "return",
                "registers": dict((name, mu.reg_read(REGISTER[name]))
                                  for name in REGISTERS),
                "esp": mu.reg_read(UC_X86_REG_ESP),
                "win": bytes(mu.mem_read(WIN_BASE, WIN_SIZE)),
                "guard": bytes(mu.mem_read(GUARD, GUARD_SIZE)),
                "above": bytes(mu.mem_read(ENTRY_ESP, 0x10))}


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
                return (f"case {number} FUN_{FUNC:08x} arg1={case[0]:#x} "
                        f"arg2={case[1]:#x} cookie={case[2]:#x} "
                        f"answer={case[3]:#x} "
                        f"{key}: {describe(key, got[key], want[key])}")
        eip = rig.machine.mu.reg_read(UC_X86_REG_EIP)
        if eip != emu.RET_MAGIC:
            return (f"case {number} FUN_{FUNC:08x} did not return: "
                    f"eip=0x{eip:08x}")
    return None


def fixed_cases():
    """Seven shapes: both branches of the answer, a null first word, a null
    second word, words that look like pointers into the image, a zero cookie
    and an all-zero set."""
    return [(1, 2, 0xBB40E64E, 4, 3), (1, 2, 0xBB40E64E, 0, 5),
            (0, 2, 0xBB40E64E, 4, 7), (1, 0, 0xBB40E64E, 9, 11),
            (0x6CC837, 0x7BF1B0, 0xBB40E64E, 4, 13),
            (0x1234, 0x5678, 0, 0, 17), (0, 0, 0xBB40E64E, 1, 19)]


def random_case(rng):
    """Two stack words, the cookie, the report answer and the seed."""
    words = (rng.choice((0, 1, 2, 0x6CC837, 0x7BF1B0, rng.getrandbits(24), MASK)),
             rng.choice((0, 1, 2, 0x6CC837, 0x7BF1B0, rng.getrandbits(24), MASK)))
    cookie = rng.choice((0, 1, 0xBB40E64E, 0x7BF1B0, rng.getrandbits(32)))
    answer = rng.choice((0, 1, 3, REPORT_FOUR, 0xFFFFFFFF, rng.getrandbits(32)))
    return (words[0], words[1], cookie, answer, rng.getrandbits(24))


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
    print(f"ok: {max(options.count, len(fixed_cases()))} cases for "
          f"FUN_{FUNC:08x} {NAME} ({len(fixed_cases())} of them fixed)")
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