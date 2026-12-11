# SPDX-License-Identifier: GPL-3.0-or-later
"""The 0x60d310 byte-run check of game.exe 1.14d, against a model transcribed
from its disassembly.

Run: cd tools/emu && .venv/bin/python byte_run_check.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0060d310

`FUN_0060d310` (141 bytes, 0x60d310..0x60d39d) is a cdecl helper with four
stack words (the end, a max count, an out1 slot and an out2 slot), the position
in EDX and the byte in ECX. It asserts the position sits below the end (line
0x45), then consumes a run of the byte while the count stays below the max,
read signed. When the run reached the end, out1 gets 1 and out2 gets 0; when
the run stopped early, out1 gets 0, the scan continues without the max, and
out2 gets 1 when the full run reaches the end. EAX answers the phase-one
count. Both epilogues end in RET 0x10, which cleans the four words.

    0060d310  PUSH EBP
    0060d311  MOV EBP,ESP
    0060d313  PUSH ESI
    0060d314  MOV ESI,dword ptr [EBP + 0x8] ; the end
    0060d317  CMP EDX,ESI
    0060d319  PUSH EDI
    0060d31a  JC 0x0060d338
    0060d31c  PUSH 0x45                     ; line 69
    0060d31e  CALL 0x00408090               ; hands back its call site
    0060d323  PUSH EAX
    0060d324  PUSH 0x6cc837                 ; the empty file name
    0060d329  CALL 0x00408a60               ; the diagnostic
    0060d32e  ADD ESP,0xc
    0060d331  PUSH -0x1
    0060d333  CALL 0x00681e09               ; the fatal exit
    0060d338  MOV EDI,dword ptr [EBP + 0xc] ; the max count
    0060d33b  XOR EAX,EAX
    0060d33d  LEA ECX,[ECX]
    0060d340  CMP CL,byte ptr [EDX]
    0060d342  JNZ 0x0060d352
    0060d344  CMP EAX,EDI
    0060d346  JGE 0x0060d352
    0060d348  ADD EDX,0x1
    0060d34b  ADD EAX,0x1
    0060d34e  CMP EDX,ESI
    0060d350  JC 0x0060d340
    0060d352  CMP EDX,ESI
    0060d354  JNZ 0x0060d36e
    0060d356  MOV ECX,dword ptr [EBP + 0x10]; the out1 slot
    0060d359  MOV EDX,dword ptr [EBP + 0x14]; the out2 slot
    0060d35c  POP EDI
    0060d35d  MOV dword ptr [ECX],0x1
    0060d363  MOV dword ptr [EDX],0x0
    0060d369  POP ESI
    0060d36a  POP EBP
    0060d36b  RET 0x10
    0060d36e  CMP EDX,ESI
    0060d370  MOV EDI,dword ptr [EBP + 0x10]
    0060d373  MOV dword ptr [EDI],0x0
    0060d379  JNC 0x0060d38b
    0060d37b  JMP 0x0060d380
    0060d380  CMP CL,byte ptr [EDX]
    0060d382  JNZ 0x0060d38b
    0060d384  ADD EDX,0x1
    0060d387  CMP EDX,ESI
    0060d389  JC 0x0060d380
    0060d38b  XOR ECX,ECX
    0060d38d  CMP EDX,ESI
    0060d38f  MOV EDX,dword ptr [EBP + 0x14]
    0060d392  SETZ CL
    0060d395  POP EDI
    0060d396  POP ESI
    0060d397  MOV dword ptr [EDX],ECX
    0060d399  POP EBP
    0060d39a  RET 0x10

runtime-support.md "The internal-error path" describes the four-call sequence;
the oracle hooks the three callees and the exit hook raises, since the real
code does not pass it. `XrefsTo 0x60d310` on 2026-12-11 lists the two calls,
`FUN_0060d430` at `0x60d475` and `FUN_0060d840` at `0x60d8b8`, both in
SRC/SubTile.cpp (game-srcfiles.tsv); the row for `FUN_0060d7e0` in
unnamed-frontier.md notes that `FUN_0060d840` decodes through this entry into
a `0x5af`-byte buffer. `Disasm 0x60d310 0x60d39d` on 2026-12-11.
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

FUNC = 0x60D310
NAME = "byte_run_check"
ADDRESS_CALL = 0x408090                   # FUN_00408090, hands back its call site
REPORT = 0x408A60                         # FUN_00408a60, the diagnostic
FATAL_EXIT = 0x681E09                     # FUN_00681e09, exit(-1)
FILE_NAME = 0x6CC837                      # DAT_006cc837, the empty file name
SITE = 0x60D323                           # the address the CALL at 0x60d31e left
REPORT_RETURN = 0x60D32E                  # the address the report CALL left
EXIT_RETURN = 0x60D338                    # the address the exit CALL left
LINE = 0x45                               # line 69
BUFFER = emu.HEAP + 0x100800              # the bytes the entry scans
BUFFER_SIZE = 0x40
OUT1 = emu.HEAP + 0x300500                # the out1 slot
OUT2 = emu.HEAP + 0x300600                # the out2 slot
OUT_SIZE = 0x10
GUARD = emu.HEAP + 0x40000                # a buffer the entry must not touch
GUARD_SIZE = 0x20
FATAL_ANSWER = 0                          # what the diagnostic leaves in EAX
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
STOCK = bytes.fromhex("55"                # PUSH EBP
                      "8bec"              # MOV EBP,ESP
                      "56"                # PUSH ESI
                      "8b7508"            # MOV ESI,[EBP+0x8]
                      "3bd6"              # CMP EDX,ESI
                      "57"                # PUSH EDI
                      "721c"              # JC 0x60d338
                      "6a45"              # PUSH 0x45
                      "e86daddfff"        # CALL 0x408090
                      "50"                # PUSH EAX
                      "6837c86c00"        # PUSH 0x6cc837
                      "e832b7dfff"        # CALL 0x408a60
                      "83c40c"            # ADD ESP,0xc
                      "6aff"              # PUSH -0x1
                      "e8d14a0700"        # CALL 0x681e09
                      "8b7d0c"            # MOV EDI,[EBP+0xc]
                      "33c0"              # XOR EAX,EAX
                      "8d4900"            # LEA ECX,[ECX]
                      "3a0a"              # CMP CL,[EDX]
                      "750e"              # JNZ 0x60d352
                      "3bc7"              # CMP EAX,EDI
                      "7d0a"              # JGE 0x60d352
                      "83c201"            # ADD EDX,0x1
                      "83c001"            # ADD EAX,0x1
                      "3bd6"              # CMP EDX,ESI
                      "72ee"              # JC 0x60d340
                      "3bd6"              # CMP EDX,ESI
                      "7518"              # JNZ 0x60d36e
                      "8b4d10"            # MOV ECX,[EBP+0x10]
                      "8b5514"            # MOV EDX,[EBP+0x14]
                      "5f"                # POP EDI
                      "c70101000000"      # MOV dword ptr [ECX],0x1
                      "c70200000000"      # MOV dword ptr [EDX],0x0
                      "5e"                # POP ESI
                      "5d"                # POP EBP
                      "c21000"            # RET 0x10
                      "3bd6"              # CMP EDX,ESI
                      "8b7d10"            # MOV EDI,[EBP+0x10]
                      "c70700000000"      # MOV dword ptr [EDI],0x0
                      "7310"              # JNC 0x60d38b
                      "eb03"              # JMP 0x60d380
                      "8d4900"            # LEA ECX,[ECX]
                      "3a0a"              # CMP CL,[EDX]
                      "7507"              # JNZ 0x60d38b
                      "83c201"            # ADD EDX,0x1
                      "3bd6"              # CMP EDX,ESI
                      "72f5"              # JC 0x60d380
                      "33c9"              # XOR ECX,ECX
                      "3bd6"              # CMP EDX,ESI
                      "8b5514"            # MOV EDX,[EBP+0x14]
                      "0f94c1"            # SETZ CL
                      "5f"                # POP EDI
                      "5e"                # POP ESI
                      "890a"              # MOV dword ptr [EDX],ECX
                      "5d"                # POP EBP
                      "c21000")           # RET 0x10
assert len(STOCK) == 0x60D39D - FUNC, f"STOCK is {len(STOCK)} bytes"
MASK = 0xFFFFFFFF
SIGN_BIT = 0x80000000
CALL_LIMIT = 20000
STACK_WINDOW = 0x40                       # the fatal path reaches 0x1c below
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 20                  # the return word and the four arguments
ESP_AFTER_RET = ENTRY_ESP + 0x14          # RET 0x10 pops the return word and the four
EXIT_ESP = ENTRY_ESP - 0x14               # the frame plus one word, the exit has not popped
SAVED_EBP = 0x3C                          # ENTRY_ESP - 0x4, the PUSH EBP
SAVED_ESI = 0x38                          # ENTRY_ESP - 0x8, the PUSH ESI
SAVED_EDI = 0x34                          # ENTRY_ESP - 0xC, the PUSH EDI
EXIT_WORD = 0x30                          # ENTRY_ESP - 0x10
EXIT_RETURN_WORD = 0x2C                   # ENTRY_ESP - 0x14
TEXT_WORD = 0x28                          # ENTRY_ESP - 0x18
REPORT_RETURN_WORD = 0x24                 # ENTRY_ESP - 0x1C
ARG0_WORD = 0x04                          # ENTRY_ESP + 0x4, the end
ARG1_WORD = 0x08                          # ENTRY_ESP + 0x8, the max count
ARG2_WORD = 0x0C                          # ENTRY_ESP + 0xC, the out1 slot
ARG3_WORD = 0x10                          # ENTRY_ESP + 0x10, the out2 slot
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
    """The seven registers the entry sees; the case sets ECX and EDX."""
    low = seed & 0xFFFF
    return {"eax": 0x1A000000 + low, "ebx": 0x2B000000 + low,
            "ecx": 0x0C0C0000 + low, "edx": 0x99990000 + low,
            "esi": 0x5E000000 + low, "edi": 0x6F000000 + low,
            "ebp": 0x7FFE0000 + low}


def scan(case, mutation=None):
    """The two scan phases; answers the path, the phase-one count, the final
    position, and the two out words (None means the entry does not write it)."""
    buf, pos, end, byte, maxn, _seed = case
    c = byte & 0xFF
    p, count = pos, 0
    limit = signed32(OUT1) if mutation == "max_read_from_out1_slot" \
        else signed32(maxn)
    while p < end:
        if mutation != "first_byte_check_is_missing" and buf[p] != c:
            break
        if mutation == "max_test_is_missing":
            pass
        elif mutation == "count_comparison_is_unsigned":
            if count >= (maxn & MASK):
                break
        elif count >= limit:
            break
        p += 1
        count += 1
    if p == end:
        out1 = 0 if mutation == "out1_write_value_is_not_one" else 1
        out2 = None if mutation == "out2_write_missing" else 0
        return "A", count, p, out1, out2
    out1 = None if mutation == "phase2_entry_writes_out1_missing" else 0
    while p < end:
        if mutation == "phase2_scan_is_missing" or buf[p] != c:
            break
        p += 1
    out2 = 1 if p == end else 0
    if mutation == "out2_value_is_inverted":
        out2 = 1 - out2
    if mutation == "out2_write_missing":
        out2 = None
    return "B", count, p, out1, out2


def control_image(case, mutation=None):
    """The buffer the case seeds, as the run leaves it in memory."""
    buf = case[0]
    image = bytearray(pattern(BUFFER_SIZE, case[5]))
    image[0:len(buf)] = buf
    if mutation == "buffer_written":
        image = bytearray(b"\x00" * 4) + image[4:]
    return bytes(image)


def line_of(mutation):
    return LINE + 1 if mutation == "line_is_plus_one" else LINE


def model(case, mutation=None):
    """What the entry should leave: the seven registers, `ESP`, the calls it
    makes, the two out words, the buffer, the guard and the two stack windows."""
    buf, pos, end, byte, maxn, seed = case
    incoming = incoming_of(seed)
    incoming["ecx"] = byte & 0xFF          # the byte rides in ECX
    incoming["edx"] = BUFFER + pos         # the position rides in EDX
    registers = dict(incoming)
    calls = []
    fatal = pos >= end
    if mutation == "bounds_test_is_missing":
        fatal = False
    elif mutation == "bounds_test_is_le":
        fatal = pos <= end
    elif mutation == "bounds_compare_is_reversed":
        fatal = pos < end
    out1_bytes = pattern(4, seed)
    out2_bytes = pattern(4, seed ^ 0x55)
    if fatal:
        registers["eax"] = FATAL_ANSWER   # the diagnostic answers 0, then the exit
        registers["esi"] = BUFFER + end    # MOV ESI,[EBP+8] ran before the check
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
        path, count, _p, out1, out2 = scan(case, mutation)
        registers["eax"] = 0 if mutation == "eax_answer_is_zero" else count
        registers["edx"] = OUT2
        registers["ecx"] = 0 if mutation == "final_ecx_is_not_the_answer" \
            else (OUT1 if path == "A" else out2)
        if out1 is not None:
            out1_bytes = dword(out1)
        if out2 is not None:
            out2_bytes = dword(out2)
        esp = ESP_AFTER_RET
        if mutation == "ret_does_not_pop_the_args":
            esp = ENTRY_ESP + 4
    for name in REGISTERS:
        if mutation == f"{name}_clobbered":
            registers[name] = 0
    below = bytearray(pattern(STACK_WINDOW, seed))
    if mutation != "saved_ebp_missing":
        below[SAVED_EBP:SAVED_EBP + 4] = dword(incoming["ebp"])
    if mutation != "saved_esi_missing":
        below[SAVED_ESI:SAVED_ESI + 4] = dword(incoming["esi"])
    if mutation != "saved_edi_missing":
        below[SAVED_EDI:SAVED_EDI + 4] = dword(incoming["edi"])
    if fatal:
        if mutation != "exit_word_missing":
            below[EXIT_WORD:EXIT_WORD + 4] = dword(
                0 if mutation == "exit_word_is_not_minus_one" else MASK)
        if mutation != "exit_return_missing":
            below[EXIT_RETURN_WORD:EXIT_RETURN_WORD + 4] = dword(EXIT_RETURN)
        if mutation != "text_word_missing":
            below[TEXT_WORD:TEXT_WORD + 4] = dword(
                0 if mutation == "text_word_is_not_the_file_name"
                else FILE_NAME)
        if mutation != "report_return_missing":
            below[REPORT_RETURN_WORD:REPORT_RETURN_WORD + 4] = \
                dword(REPORT_RETURN)
    guard = bytearray(pattern(GUARD_SIZE, seed))
    if mutation == "guard_written":
        guard = bytearray(b"\x00" * 4) + guard[4:]
    above = bytearray(pattern(STACK_WINDOW, seed))
    above[0:4] = (dword(0) if mutation == "return_word_written"
                  else dword(emu.RET_MAGIC))
    if mutation != "arg_words_missing":
        above[ARG0_WORD:ARG0_WORD + 4] = dword(BUFFER + end)
        above[ARG1_WORD:ARG1_WORD + 4] = dword(maxn)
        above[ARG2_WORD:ARG2_WORD + 4] = dword(OUT1)
        above[ARG3_WORD:ARG3_WORD + 4] = dword(OUT2)
    return {"calls": tuple(calls), "registers": registers, "esp": esp,
            "out1": out1_bytes, "out2": out2_bytes,
            "buffer": control_image(case, mutation),
            "guard": bytes(guard), "below": bytes(below),
            "above": bytes(above)}


MUTATIONS = ("bounds_test_is_missing", "bounds_test_is_le",
             "bounds_compare_is_reversed", "line_is_plus_one",
             "address_call_missing", "report_call_missing", "exit_call_missing",
             "site_is_not_the_call_site", "exit_word_is_not_minus_one",
             "text_word_is_not_the_file_name", "exit_word_missing",
             "exit_return_missing", "text_word_missing",
             "report_return_missing", "saved_ebp_missing", "saved_esi_missing",
             "saved_edi_missing", "count_comparison_is_unsigned",
             "max_test_is_missing", "max_read_from_out1_slot",
             "first_byte_check_is_missing", "phase2_scan_is_missing",
             "phase2_entry_writes_out1_missing", "out1_write_value_is_not_one",
             "out2_value_is_inverted", "out2_write_missing",
             "eax_answer_is_zero", "final_ecx_is_not_the_answer",
             "ret_does_not_pop_the_args", "arg_words_missing",
             "eax_clobbered", "ebx_clobbered", "ecx_clobbered", "edx_clobbered",
             "esi_clobbered", "edi_clobbered", "ebp_clobbered",
             "buffer_written", "guard_written", "return_word_written")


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
    """One emulator running the entry with the three error-path callees hooked
    and the buffer, the two out slots, the guard and the stack windows the case
    seeds."""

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
        """(the buffer bytes, the position offset, the end offset, the byte,
        the max count, the seed)."""
        machine = self.machine
        mu = machine.mu
        buf, pos, end, byte, maxn, seed = case
        incoming = incoming_of(seed)
        incoming["ecx"] = byte & 0xFF
        incoming["edx"] = BUFFER + pos
        self.calls = []
        self.exit_esp = 0
        mu.mem_write(BUFFER, pattern(BUFFER_SIZE, seed))
        mu.mem_write(BUFFER, buf)
        mu.mem_write(OUT1, pattern(OUT_SIZE, seed))
        mu.mem_write(OUT2, pattern(OUT_SIZE, seed ^ 0x55))
        mu.mem_write(GUARD, pattern(GUARD_SIZE, seed))
        mu.mem_write(ENTRY_ESP - STACK_WINDOW, pattern(STACK_WINDOW, seed))
        mu.mem_write(ENTRY_ESP, pattern(STACK_WINDOW, seed))
        ended = "return"
        try:
            machine.call(FUNC, BUFFER + end, maxn, OUT1, OUT2,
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
                "out1": bytes(mu.mem_read(OUT1, 4)),
                "out2": bytes(mu.mem_read(OUT2, 4)),
                "buffer": bytes(mu.mem_read(BUFFER, BUFFER_SIZE)),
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
                return (f"case {number} FUN_{FUNC:08x} pos={case[1]:#x} "
                        f"end={case[2]:#x} byte={case[3]:#x} max={case[4]:#x} "
                        f"{key}: {describe(key, got[key], want[key])}")
        if got["ended"] != "exit":
            eip = rig.machine.mu.reg_read(UC_X86_REG_EIP)
            if eip != emu.RET_MAGIC:
                return (f"case {number} FUN_{FUNC:08x} did not return: "
                        f"eip=0x{eip:08x}")
    return None


def fixed_cases():
    """Eight shapes: the run reaching the end within the max, the run cut by
    the max and continued to the end, a mismatch on the first byte, the fatal
    position at the end, a negative max, a run ending exactly at the max, a
    one-byte run, and an offset run."""
    return [(b"\xaa" * 8, 0, 8, 0xAA, 10, 3),
            (b"\xaa" * 8, 0, 8, 0xAA, 3, 5),
            (b"\xbb\xcc\xdd\xaa\xaa\xaa\xaa\xaa", 0, 8, 0xAA, 10, 7),
            (b"\xaa" * 8, 8, 8, 0xAA, 5, 11),
            (b"\xaa" * 8, 0, 8, 0xAA, MASK - 2, 13),
            (b"\xaa" * 4, 0, 4, 0xAA, 4, 17),
            (b"\xaa\xbb\xcc\xdd", 0, 4, 0xAA, 10, 19),
            (b"\xaa" * 8, 2, 6, 0xAA, 20, 23)]


def random_case(rng):
    """A buffer with runs, a position, an end, the byte, the max count, and
    the seed."""
    length = rng.choice((1, 2, 4, 8, 16, 0x20))
    buf = bytearray()
    while len(buf) < length:
        buf.extend(bytes((rng.choice((0x00, 0xAA, 0xBB, 0xCC, 0xFF)),))
                   * rng.choice((1, 1, 2, 3, 8)))
    buf = bytes(buf[:length])
    end = rng.choice((length, length, rng.randrange(length + 1)))
    pos = rng.choice((0, rng.randrange(length + 1), rng.randrange(length + 1)))
    byte = rng.choice((0x00, 0xAA, 0xBB, 0xCC, 0xFF, rng.randrange(256)))
    maxn = rng.choice((0, 1, 2, 3, 4, 8, MASK, MASK - 2,
                       rng.randrange(1, 16))) & MASK
    return (buf, pos, end, byte, maxn, rng.getrandbits(24))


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