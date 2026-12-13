# SPDX-License-Identifier: GPL-3.0-or-later
"""The 0x60fe90 allocate-and-link node of game.exe 1.14d, against a model
transcribed from its disassembly.

Run: cd tools/emu && .venv/bin/python node_alloc_and_link.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0060fe90

`FUN_0060fe90` (85 bytes, 0x60fe90..0x60fee5) takes an object in ECX and three
stack words. It allocates through `FUN_00413020` (`storm_mem_alloc`) with the
second word plus 0x18 as the size, the word `0x74364c` as the file, -2 as the
line and the third word or'd with 8 as the flags; when the allocation succeeds it
zeroes the five dwords at `+0x4..+0x14` of the result. When the first stack word
is not null it then links the result with `FUN_0060e490` (`stpl_list_link_node`)
and answers the result either way.

    0060fe90  PUSH EBP
    0060fe91  MOV EBP,ESP
    0060fe93  MOV EAX,dword ptr [EBP + 0x10]  ; the third stack word
    0060fe96  PUSH ESI
    0060fe97  PUSH EDI
    0060fe98  OR EAX,0x8
    0060fe9b  PUSH EAX
    0060fe9c  MOV EDI,ECX                     ; the object
    0060fe9e  MOV ECX,dword ptr [EBP + 0xc]   ; the second stack word
    0060fea1  PUSH -0x2
    0060fea3  PUSH 0x74364c
    0060fea8  ADD ECX,0x18
    0060feab  PUSH ECX
    0060feac  CALL 0x00413020                 ; storm_mem_alloc
    0060feb1  XOR ECX,ECX
    0060feb3  CMP EAX,ECX
    0060feb5  JZ 0x0060feca
    0060feb7  MOV dword ptr [EAX + 0x4],ECX
    0060feba  MOV dword ptr [EAX + 0x8],ECX
    0060febd  MOV dword ptr [EAX + 0xc],ECX
    0060fec0  MOV dword ptr [EAX + 0x10],ECX
    0060fec3  MOV dword ptr [EAX + 0x14],ECX
    0060fec6  MOV ESI,EAX
    0060fec8  JMP 0x0060fecc
    0060feca  XOR ESI,ESI
    0060fecc  MOV EAX,dword ptr [EBP + 0x8]   ; the first stack word
    0060fecf  CMP EAX,ECX
    0060fed1  JZ 0x0060fedd
    0060fed3  PUSH ECX
    0060fed4  PUSH EAX
    0060fed5  PUSH ESI
    0060fed6  MOV ECX,EDI
    0060fed8  CALL 0x0060e490                 ; stpl_list_link_node
    0060fedd  POP EDI
    0060fede  MOV EAX,ESI
    0060fee0  POP ESI
    0060fee1  POP EBP
    0060fee2  RET 0xc

`ECX` is still 0 at the `CMP` at `0x60fecf`, so the test is on the first stack
word alone. The epilogue fixes both callees' stack cleaning: `POP EDI` has to
land on the slot `PUSH EDI` wrote, which needs the allocator to take its four
words and the link to take its three. The word `0x74364c` holds the string
`.?AUStringEntryNode@@`. `XrefsTo 0x60fe90` on 2026-12-10 lists no reference.
`DumpBytes 0x60fe90 0x60fee5 85` on 2026-12-10.
`--mutation-check` plants one defect at a time in the model and requires each of
them to be caught. Checks game.exe only.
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

FUNC = 0x60FE90
NAME = "node_alloc_and_link"
ALLOC = 0x413020                            # FUN_00413020, storm_mem_alloc
LINK = 0x60E490                             # FUN_0060e490, stpl_list_link_node
FILE_WORD = 0x74364C                        # the string .?AUStringEntryNode@@
LINE = -2                                   # the line handed to storm_mem_alloc
FLAG_BIT = 0x8                              # the flag the entry always sets
SIZE_OFFSET = 0x18                          # added to the second stack word
NODE_SIZE = 0x40                            # the buffer the allocator stand-in hands back
FIRST_FIELD = 0x4                           # the first dword the entry zeroes
LAST_FIELD = 0x14                           # the last one
ARG_COUNT = 3                               # the stack words the entry takes
ALLOC_RETURN = 0x60Feb1                     # the address the CALL at 0x60feac left
LINK_RETURN = 0x60FedD                      # the address the CALL at 0x60fed8 left
NODE = emu.HEAP + 0x100000                  # the buffer the allocator stand-in hands back
OBJECT = NODE - 0x1000                      # the list head the entry receives in ECX
ALLOC_ANSWER = NODE                         # what the allocator stand-in answers on success
GUARD = emu.HEAP + 0x40000                  # a buffer the entry must not touch
GUARD_SIZE = 0x20
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
STOCK = bytes.fromhex("55"                  # PUSH EBP
                      "8bec"                # MOV EBP,ESP
                      "8b4510"              # MOV EAX,[EBP+0x10]
                      "56"                  # PUSH ESI
                      "57"                  # PUSH EDI
                      "83c808"              # OR EAX,0x8
                      "50"                  # PUSH EAX
                      "8bf9"                # MOV EDI,ECX
                      "8b4d0c"              # MOV ECX,[EBP+0xc]
                      "6afe"                # PUSH -0x2
                      "684c367400"          # PUSH 0x74364c
                      "83c118"              # ADD ECX,0x18
                      "51"                  # PUSH ECX
                      "e86f31e0ff"          # CALL 0x413020
                      "33c9"                # XOR ECX,ECX
                      "3bc1"                # CMP EAX,ECX
                      "7413"                # JZ 0x60feca
                      "894804"              # MOV dword ptr [EAX+0x4],ECX
                      "894808"              # MOV dword ptr [EAX+0x8],ECX
                      "89480c"              # MOV dword ptr [EAX+0xc],ECX
                      "894810"              # MOV dword ptr [EAX+0x10],ECX
                      "894814"              # MOV dword ptr [EAX+0x14],ECX
                      "8bf0"                # MOV ESI,EAX
                      "eb02"                # JMP 0x60fecc
                      "33f6"                # XOR ESI,ESI
                      "8b4508"              # MOV EAX,[EBP+0x8]
                      "3bc1"                # CMP EAX,ECX
                      "740a"                # JZ 0x60fedd
                      "51"                  # PUSH ECX
                      "50"                  # PUSH EAX
                      "56"                  # PUSH ESI
                      "8bcf"                # MOV ECX,EDI
                      "e8b3e5ffff"          # CALL 0x60e490
                      "5f"                  # POP EDI
                      "8bc6"                # MOV EAX,ESI
                      "5e"                  # POP ESI
                      "5d"                  # POP EBP
                      "c20c00")             # RET 0xc
assert len(STOCK) == 0x60FEE5 - FUNC, f"STOCK is {len(STOCK)} bytes"
MASK = 0xFFFFFFFF
CALL_LIMIT = 20000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 4 * (1 + ARG_COUNT)   # the return word and the three arguments
ESP_AFTER_RET = ENTRY_ESP + 4 * (1 + ARG_COUNT)   # the RET 0xc pops them
WIN_BASE = ENTRY_ESP - 0x20                 # the words the entry pushes
WIN_SIZE = 0x20                             # up to ENTRY_ESP - 0x4
ALLOC_RET = 0x00                            # WIN_BASE, the CALL at 0x60feac's word
SIZE_WORD = 0x04                            # WIN_BASE + 0x1c, the second word plus 0x18
FILE_WORD_SLOT = 0x08                       # WIN_BASE + 0x18
LINE_WORD = 0x0C                            # WIN_BASE + 0x14
FLAGS_WORD = 0x10                           # WIN_BASE + 0x10
LINK_RET = 0x04                             # WIN_BASE + 0x1c, the CALL at 0x60fed3's word
LINK_NODE = 0x08                            # WIN_BASE + 0x18, ESI
LINK_OTHER = 0x0C                           # WIN_BASE + 0x14, the first stack word
LINK_AFTER = 0x10                           # WIN_BASE + 0x10, the null
SAVED_EDI = 0x14                            # WIN_BASE + 0xc
SAVED_ESI = 0x18                            # WIN_BASE + 0x8
SAVED_EBP = 0x1C                            # WIN_BASE + 0x4
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")
CLOBBERED = ("eax", "ebx", "edx", "esi", "edi", "ebp")   # the ones the model can zero
ENTRY_REGISTERS = ("eax", "ebx", "esi", "edi", "ebp")   # what regs supplies


class Fatal(Exception):
    """Raised when a case reaches an address the entry does not."""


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


def model(case, mutation=None):
    """What the entry should leave: the seven registers, `ESP`, the two calls it
    makes, the window it built, the node, the guard and the stack above it."""
    first, second, third, allocates, seed = case
    incoming = incoming_of(seed)
    registers = dict(incoming)
    node = ALLOC_ANSWER if allocates else 0
    if mutation == "node_is_not_the_alloc_answer":
        node = 0 if allocates else ALLOC_ANSWER
    registers["eax"] = node          # ESI is restored by POP ESI in the epilogue
    links = first != 0
    if mutation == "link_runs_when_the_word_is_null":
        links = True
    if mutation == "link_skipped_when_the_word_is_set":
        links = False
    if mutation == "ecx_clobbered":
        registers["ecx"] = 0
    elif links:
        registers["ecx"] = 0 if mutation == "link_ecx_is_not_the_object" else OBJECT
    else:
        registers["ecx"] = 0
    calls = []
    size = second + SIZE_OFFSET
    flags = third | FLAG_BIT
    if mutation == "alloc_size_is_not_the_word_plus_the_offset":
        size = second
    if mutation == "alloc_size_offset_is_wrong":
        size = second + 0x14
    if mutation == "alloc_file_is_not_the_word":
        file_word = 0
    else:
        file_word = FILE_WORD
    if mutation == "alloc_line_is_not_minus_two":
        line = LINE + 1
    else:
        line = LINE
    if mutation == "alloc_flags_are_not_or_ed":
        flags = third | 0x10
    if mutation == "alloc_flags_are_the_word_alone":
        flags = third
    if mutation != "alloc_call_missing":
        calls.append(("alloc", (size, file_word, line & MASK, flags)))
    if links:
        calls.append(("link", (
            0 if mutation == "link_ecx_is_not_the_object" else OBJECT,
            0 if mutation == "link_node_is_not_the_answer" else node,
            0 if mutation == "link_other_is_not_the_first_word" else first,
            1 if mutation == "link_null_word_is_not_null" else 0)))
    esp = ESP_AFTER_RET
    if mutation == "ret_does_not_pop_the_words":
        esp = ENTRY_ESP + 4
    for name in CLOBBERED:
        if mutation == f"{name}_clobbered":
            registers[name] = 0
    win = bytearray(pattern(WIN_SIZE, seed))
    alloc_site = 0x60Feb5 if mutation == "alloc_call_site_is_wrong" else ALLOC_RETURN
    win[ALLOC_RET:ALLOC_RET + 4] = dword(alloc_site)
    win[SIZE_WORD:SIZE_WORD + 4] = dword(size)
    win[FILE_WORD_SLOT:FILE_WORD_SLOT + 4] = dword(file_word)
    win[LINE_WORD:LINE_WORD + 4] = dword(line & MASK)
    win[FLAGS_WORD:FLAGS_WORD + 4] = dword(flags)
    if links:
        if mutation == "alloc_does_not_pop_its_words":
            # the link's pushes land one slot lower and cover the return word
            win[ALLOC_RET:ALLOC_RET + 4] = dword(0)
        else:
            win[LINK_RET:LINK_RET + 4] = dword(
                0x60Fee0 if mutation == "link_call_site_is_wrong" else LINK_RETURN)
        win[LINK_NODE:LINK_NODE + 4] = dword(node)
        win[LINK_OTHER:LINK_OTHER + 4] = dword(first)
        if mutation != "link_after_missing":
            win[LINK_AFTER:LINK_AFTER + 4] = dword(
                1 if mutation == "link_null_word_is_not_null" else 0)
    if mutation != "saved_edi_missing":
        win[SAVED_EDI:SAVED_EDI + 4] = dword(incoming["edi"])
    if mutation != "saved_esi_missing":
        win[SAVED_ESI:SAVED_ESI + 4] = dword(incoming["esi"])
    if mutation != "saved_ebp_missing":
        win[SAVED_EBP:SAVED_EBP + 4] = dword(incoming["ebp"])
    body = bytearray(pattern(NODE_SIZE, seed))
    if allocates:
        start = FIRST_FIELD + 4 if mutation == "zero_start_offset_is_wrong" else FIRST_FIELD
        end = LAST_FIELD if mutation != "zero_count_is_short" else LAST_FIELD - 4
        if mutation != "zero_fields_missing":
            body[start:end + 4] = b"\x00" * (end + 4 - start)
        if mutation == "zero_fields_are_not_zero":
            body[FIRST_FIELD:LAST_FIELD + 4] = pattern(LAST_FIELD + 4, seed)[FIRST_FIELD:LAST_FIELD + 4]
        if mutation == "node_buffer_written":
            body = bytearray(b"\x00" * NODE_SIZE)
    guard = bytearray(pattern(GUARD_SIZE, seed))
    if mutation == "guard_written":
        guard = bytearray(b"\x00" * 4) + guard[4:]
    above = bytearray(pattern(0x10, seed))
    above[0:4] = (dword(0) if mutation == "return_word_written"
                  else dword(emu.RET_MAGIC))
    for index, word in enumerate((first, second, third)):
        above[4 + 4 * index:8 + 4 * index] = dword(
            0 if mutation == "argument_words_cleared" else word)
    return {"calls": tuple(calls), "registers": registers, "esp": esp,
            "win": bytes(win), "node": bytes(body), "guard": bytes(guard),
            "above": bytes(above)}


MUTATIONS = ("alloc_call_missing", "alloc_size_is_not_the_word_plus_the_offset",
             "alloc_size_offset_is_wrong", "alloc_file_is_not_the_word",
             "alloc_line_is_not_minus_two", "alloc_flags_are_not_or_ed",
             "alloc_flags_are_the_word_alone", "alloc_does_not_pop_its_words",
             "alloc_call_site_is_wrong", "node_is_not_the_alloc_answer",
             "zero_fields_missing", "zero_fields_are_not_zero",
             "zero_start_offset_is_wrong", "zero_count_is_short",
             "node_buffer_written", "link_runs_when_the_word_is_null",
             "link_skipped_when_the_word_is_set", "link_ecx_is_not_the_object",
             "link_node_is_not_the_answer", "link_other_is_not_the_first_word",
             "link_null_word_is_not_null", "link_after_missing",
             "link_call_site_is_wrong", "saved_edi_missing", "saved_esi_missing",
             "saved_ebp_missing", "ret_does_not_pop_the_words",
             "return_word_written",
             "argument_words_cleared",
             "ebx_clobbered", "edx_clobbered", "esi_clobbered", "edi_clobbered",
             "ebp_clobbered", "eax_clobbered", "ecx_clobbered")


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
    """One emulator running the entry with the allocator and the list link
    hooked, and the node, the guard and the window the case seeds."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        if bytes(machine.read(FUNC, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} does not carry the {len(STOCK)} body "
                             f"bytes the oracle rebuilds")
        self.calls = []
        self.allocates = True
        machine.hook(ALLOC, self.on_alloc, 4)
        machine.hook(LINK, self.on_link, 3)

    def on_alloc(self, current):
        """storm_mem_alloc: size, file, line and flags on the stack, and the
        answer depends on the case."""
        self.calls.append(("alloc", tuple(current.arg(index)
                                          for index in range(4))))
        return ALLOC_ANSWER if self.allocates else 0

    def on_link(self, current):
        """stpl_list_link_node: the object in ECX, the node, the other word and
        the flag on the stack."""
        self.calls.append(("link", (
            current.mu.reg_read(UC_X86_REG_ECX),
            *[current.arg(index) for index in range(3)])))
        return 0

    def run(self, case):
        """(the three stack words, whether the allocation succeeds, the seed)."""
        machine = self.machine
        mu = machine.mu
        first, second, third, allocates, seed = case
        incoming = incoming_of(seed)
        self.calls = []
        self.allocates = allocates
        mu.mem_write(NODE, pattern(NODE_SIZE, seed))
        mu.mem_write(GUARD, pattern(GUARD_SIZE, seed))
        mu.mem_write(WIN_BASE, pattern(WIN_SIZE, seed))
        mu.mem_write(ENTRY_ESP, pattern(0x10, seed))
        machine.call(FUNC, first, second, third, limit=CALL_LIMIT,
                     ecx=OBJECT, edx=incoming["edx"],
                     regs=dict((name, incoming[name]) for name in ENTRY_REGISTERS))
        return {"calls": tuple(self.calls), "ended": "return",
                "registers": dict((name, mu.reg_read(REGISTER[name]))
                                  for name in REGISTERS),
                "esp": mu.reg_read(UC_X86_REG_ESP),
                "win": bytes(mu.mem_read(WIN_BASE, WIN_SIZE)),
                "node": bytes(mu.mem_read(NODE, NODE_SIZE)),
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
                return (f"case {number} FUN_{FUNC:08x} words="
                        f"({case[0]:#x}, {case[1]:#x}, {case[2]:#x}) "
                        f"allocates={case[3]} "
                        f"{key}: {describe(key, got[key], want[key])}")
        eip = rig.machine.mu.reg_read(UC_X86_REG_EIP)
        if eip != emu.RET_MAGIC:
            return (f"case {number} FUN_{FUNC:08x} did not return: "
                    f"eip=0x{eip:08x}")
    return None


def fixed_cases():
    """Five shapes: an allocation that succeeds with a set first word, one that
    fails, a null first word, a third word that already carries the flag bit, and
    a zero size word."""
    return [(1, 0x20, 0, True, 3), (1, 0x20, 0, False, 5), (0, 0x20, 0, True, 7),
            (1, 0, 8, True, 11), (1, 0, 0x102, False, 13)]


def random_case(rng):
    """Three stack words, whether the allocation succeeds, and the seed."""
    words = tuple(rng.choice((0, 1, 0x20, 8, 0x102, 0x18, rng.getrandbits(16)))
                  for _ in range(3))
    return (words[0], words[1], words[2], rng.choice((True, False)),
            rng.getrandbits(24))


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=300)
    parser.add_argument("--mutation-check", action="store_true")
    options = parser.parse_args()
    if options.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = options.exe or Path(os.environ.get("D2D_GAME_EXE", ""))
    if not exe or not Path(exe).is_file():
        raise SystemExit("pass --exe /path/to/game.exe (1.14d)")
    digest = hashlib.sha256(Path(exe).read_bytes()).hexdigest()
    if digest != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d (sha256 {digest})")
    message = check(exe, options.seed, options.count)
    if message:
        raise SystemExit(f"FAIL {message}")
    ran = max(options.count, len(fixed_cases()))
    print(f"ok: {ran} cases for FUN_{FUNC:08x} {NAME} "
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