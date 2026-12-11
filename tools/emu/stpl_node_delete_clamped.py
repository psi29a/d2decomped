# SPDX-License-Identifier: GPL-3.0-or-later
"""The 0x60f270 stpl node delete clamped of game.exe 1.14d, against a model
transcribed from its disassembly.

Run: cd tools/emu && .venv/bin/python stpl_node_delete_clamped.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0060f270

`FUN_0060f270` (68 bytes, 0x60f270..0x60f2b4) is a fastcall on a header in `ECX`
with one stack word, a node. It reads a dword through the header, keeps the
larger of that dword and 0, deletes the node and answers the kept value.

    0060f270  PUSH EBP
    0060f271  MOV EBP,ESP
    0060f273  PUSH ESI
    0060f274  MOV ESI,dword ptr [EBP + 0x8]  ; the node
    0060f277  TEST ESI,ESI
    0060f279  PUSH EDI
    0060f27a  JZ 0x0060f282
    0060f27c  MOV EAX,dword ptr [ECX]        ; the header's base
    0060f27e  ADD EAX,ESI
    0060f280  JMP 0x0060f285
    0060f282  LEA EAX,[ECX + 0x4]            ; a null node reads the header
    0060f285  MOV EAX,dword ptr [EAX + 0x4]  ; the dword
    0060f288  XOR ECX,ECX
    0060f28a  TEST EAX,EAX
    0060f28c  SETLE CL                       ; 1 when the dword is at most 0
    0060f28f  SUB ECX,0x1                    ; 0 or -1
    0060f292  AND ECX,EAX                    ; the larger of the two
    0060f294  MOV EDI,ECX
    0060f296  MOV ECX,ESI
    0060f298  CALL 0x0060eae0                ; the node cleanup
    0060f29d  PUSH 0x0
    0060f29f  PUSH -0x2
    0060f2a1  PUSH 0x74364c                  ; ".?AUStringEntryNode@@"
    0060f2a6  PUSH ESI
    0060f2a7  CALL 0x00412650                ; SMemFree, four stack words
    0060f2ac  MOV EAX,EDI
    0060f2ae  POP EDI
    0060f2af  POP ESI
    0060f2b0  POP EBP
    0060f2b1  RET 0x4

A node of 0 reads `[ECX + 8]`; any other node reads the dword four bytes past
`[ECX] + node`. `SETLE` compares signed and `SUB ECX,0x1` turns its 1 into 0, so
a dword above 0 signed is kept and one at or below 0 answers 0. The same delete pair with the same tag is
`FUN_0060ffa0` (`string_entry_node_delete`, unnamed-frontier.md), which drops
the value this one returns.

`XrefsTo 0x60f270` on 2026-12-10 lists no reference. The observables are the two
calls with their words, the two buffers, the seven registers, `ESP`, the 0x20
bytes below and at the entry `ESP` and a guard buffer. `--mutation-check` plants
one defect at a time in the model and requires each of them to be caught.
Checks game.exe only.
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

FUNC = 0x60F270
NAME = "stpl_node_delete_clamped"
CLEANUP = 0x60EAE0                          # the node cleanup, fastcall on ECX
SMEM_FREE = 0x412650                        # SMemFree(ptr, file, line, flags)
TAG = 0x74364C                              # ".?AUStringEntryNode@@"
LINE = 0xFFFFFFFE                          # -2, the line SMemFree is handed
FLAGS = 0x0
CLEANUP_RETURN = 0x44440000                 # what the cleanup stub answers
FREE_RETURN = 0x55550000                    # what the SMemFree stub answers
CLEANUP_RET_WORD = 0x60F29D                 # the address the cleanup CALL left
FREE_RET_WORD = 0x60F2AC                    # the address the SMemFree CALL left
HEADER = emu.HEAP + 0x100000                # the object ECX holds
HEADER_SIZE = 0x20
HEADER_WORD = 0x31310000                    # what a null node reads at +8
BASE = emu.HEAP + 0x300000                  # the buffer [ECX] points at
BASE_SIZE = 0x400
GUARD = emu.HEAP + 0x40000                  # a buffer the entry must not touch
GUARD_SIZE = 0x20
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
STOCK = bytes.fromhex("55"              # PUSH EBP
                      "8bec"            # MOV EBP,ESP
                      "56"              # PUSH ESI
                      "8b7508"          # MOV ESI,[EBP+0x8]
                      "85f6"            # TEST ESI,ESI
                      "57"              # PUSH EDI
                      "7406"            # JZ 0x60f282
                      "8b01"            # MOV EAX,[ECX]
                      "03c6"            # ADD EAX,ESI
                      "eb03"            # JMP 0x60f285
                      "8d4104"          # LEA EAX,[ECX+0x4]
                      "8b4004"          # MOV EAX,[EAX+0x4]
                      "33c9"            # XOR ECX,ECX
                      "85c0"            # TEST EAX,EAX
                      "0f9ec1"          # SETLE CL
                      "83e901"          # SUB ECX,0x1
                      "23c8"            # AND ECX,EAX
                      "8bf9"            # MOV EDI,ECX
                      "8bce"            # MOV ECX,ESI
                      "e843f8ffff"      # CALL FUN_0060eae0
                      "6a00"            # PUSH 0x0
                      "6afe"            # PUSH -0x2
                      "684c367400"      # PUSH 0x74364c
                      "56"              # PUSH ESI
                      "e8a433e0ff"      # CALL FUN_00412650
                      "8bc7"            # MOV EAX,EDI
                      "5f"              # POP EDI
                      "5e"              # POP ESI
                      "5d"              # POP EBP
                      "c20400")         # RET 0x4
assert len(STOCK) == 0x60F2B4 - FUNC, f"STOCK is {len(STOCK)} bytes"
MASK = 0xFFFFFFFF
SIGNED_BIT = 0x80000000
CALL_LIMIT = 20000
STACK_WINDOW = 0x20
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 8                   # the return word plus one stack word
ESP_AFTER_RET = ENTRY_ESP + 4 + 4         # RET 0x4 pops the return and the word
NODE_WORD = 4                             # ENTRY_ESP + 0x4, the stack word
FREE_RET_WORD_AT = 0x0                    # ENTRY_ESP - 0x20, the SMemFree return
FREE_NODE_WORD = 0x4                      # ENTRY_ESP - 0x1c
FREE_TAG_WORD = 0x8                       # ENTRY_ESP - 0x18
FREE_LINE_WORD = 0xC                      # ENTRY_ESP - 0x14
CLEANUP_RET_WORD_AT = 0x10                # ENTRY_ESP - 0x10, then the flags word
SAVED_EDI = 0x14                          # ENTRY_ESP - 0xc
SAVED_ESI = 0x18                          # ENTRY_ESP - 0x8
SAVED_EBP = 0x1C                          # ENTRY_ESP - 0x4
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")
ENTRY_REGISTERS = ("eax", "ebx", "esi", "edi", "ebp")   # what regs supplies


def pattern(size, seed):
    """A block with no zero byte in it, so a written 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def pattern_dword(at, seed):
    """The dword the buffer pattern holds at that offset."""
    block = bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(at, at + 4))
    return struct.unpack("<I", block)[0]


def dword(value):
    return struct.pack("<I", value & MASK)


def signed(value):
    """A dword read as a signed int."""
    return value - 0x100000000 if value & SIGNED_BIT else value


def incoming_of(seed):
    """The registers the entry sees beyond ECX and EDX."""
    low = seed & 0xFFFF
    return {"eax": 0x1A000000 + low, "ebx": 0x2B000000 + low,
            "esi": 0x5E000000 + low, "edi": 0x6F000000 + low,
            "ebp": 0x7FFE0000 + low, "edx": 0x99990000 + low}


def fixed_cases():
    """Five shapes: a null node, two plain offsets and two patched reads, one
    positive and one at the signed boundary."""
    return [(0, 71, None),
            (0x10, 72, None),
            (0x40, 73, (0x44, 0x7FFFFFFF)),
            (0x100, 74, (0x104, 0x80000000)),
            (0x20, 75, (0x24, 0x00000001))]


def random_case(rng):
    """The node, the seed and an optional patched read."""
    return (rng.randrange(0, 0x80), rng.getrandbits(24), None)


def header_of(case):
    """The header buffer: the base at +0, the pattern elsewhere and a readable
    word at +8."""
    (node, seed, patch) = case
    image = bytearray(pattern(HEADER_SIZE, seed))
    image[0:4] = dword(BASE)
    image[8:12] = dword(HEADER_WORD + (seed & 0xFFFF))
    return bytes(image)


def base_of(case):
    """The buffer [ECX] points at, with the case's patch in place."""
    (node, seed, patch) = case
    image = bytearray(pattern(BASE_SIZE, seed))
    if patch:
        at, value = patch
        image[at:at + 4] = dword(value)
    return bytes(image)


def read_of(case, mutation):
    """The dword the entry reads through the header."""
    (node, seed, patch) = case
    if not node:
        if mutation == "zero_node_uses_the_base":
            return pattern_dword(node + 4, seed)
        return HEADER_WORD + (seed & 0xFFFF)
    if mutation == "nonzero_node_uses_the_header":
        return HEADER_WORD + (seed & 0xFFFF)
    if mutation == "offset_is_not_plus_four":
        return pattern_dword(node, seed)
    if patch and patch[0] == node + 4:
        return patch[1]
    return pattern_dword(node + 4, seed)


def clamped_of(value, mutation):
    """The larger of the dword and 0, signed."""
    if mutation == "clamp_is_smallest":
        return value if signed(value) <= 0 else 0
    if mutation == "clamp_is_unsigned":
        return value          # the defect: a high-bit dword survives the clamp
    if mutation == "clamped_value_missing":
        return 0
    return 0 if signed(value) <= 0 else value


def calls_of(case, mutation):
    """The cleanup and the free, with the words SMemFree is handed."""
    (node, seed, patch) = case
    calls = []
    if mutation != "cleanup_call_missing":
        target = HEADER if mutation == "cleanup_argument_is_the_header" else node
        calls.append(("cleanup", (target,)))
    if mutation != "free_call_missing":
        pointer = 0 if mutation == "free_pointer_is_zero" else node
        tag = 0x6CC824 if mutation == "free_file_is_not_the_tag" else TAG
        line = 0xFFFFFFFF if mutation == "free_line_is_not_minus_two" else LINE
        flags = 1 if mutation == "free_flags_missing" else FLAGS
        calls.append(("free", (pointer, tag, line, flags)))
    return tuple(calls)


def above_of(case, mutation):
    """The 0x20 bytes at the entry ESP: the return word and the node."""
    (node, seed, patch) = case
    above = bytearray(pattern(STACK_WINDOW, seed))
    if mutation == "return_word_written":
        above[0:4] = dword(0)
    else:
        above[0:4] = dword(emu.RET_MAGIC)
    if mutation != "node_word_missing":
        above[NODE_WORD:NODE_WORD + 4] = dword(node)
    if mutation == "above_word_written":
        above[8:12] = dword(0)
    return bytes(above)


def guard_of(case, mutation):
    """The guard buffer, which the entry must leave alone."""
    guard = pattern(GUARD_SIZE, case[1])
    if mutation == "guard_written":
        guard = b"\x00" * 4 + guard[4:]
    return bytes(guard)


def model(case, mutation=None):
    """What the entry should leave: the two calls, the two buffers, the
    registers, ESP and the two stack windows."""
    (node, seed, patch) = case
    incoming = incoming_of(seed)
    registers = dict(incoming)
    value = clamped_of(read_of(case, mutation), mutation)
    registers["eax"] = value
    registers["ecx"] = node
    if mutation == "eax_is_not_the_clamped_value":
        registers["eax"] = 0
    if mutation == "ecx_is_not_the_node":
        registers["ecx"] = HEADER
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

    calls = calls_of(case, mutation)
    below = bytearray(pattern(STACK_WINDOW, seed))
    if mutation != "free_return_word_missing":
        below[FREE_RET_WORD_AT:FREE_RET_WORD_AT + 4] = dword(FREE_RET_WORD)
    if mutation != "free_node_word_missing":
        below[FREE_NODE_WORD:FREE_NODE_WORD + 4] = dword(node)
    if mutation != "free_tag_word_missing":
        below[FREE_TAG_WORD:FREE_TAG_WORD + 4] = dword(TAG)
    if mutation != "free_line_word_missing":
        below[FREE_LINE_WORD:FREE_LINE_WORD + 4] = dword(LINE)
    if calls and calls[0][0] == "cleanup":
        below[CLEANUP_RET_WORD_AT:CLEANUP_RET_WORD_AT + 4] = dword(CLEANUP_RET_WORD)
    if len(calls) == 2:
        # SMemFree's last pushed word, the flags, lands on the cleanup's return
        below[CLEANUP_RET_WORD_AT:CLEANUP_RET_WORD_AT + 4] = dword(calls[1][1][3])
    below[SAVED_EDI:SAVED_EDI + 4] = dword(incoming["edi"])
    below[SAVED_ESI:SAVED_ESI + 4] = dword(incoming["esi"])
    if mutation != "saved_ebp_missing":
        below[SAVED_EBP:SAVED_EBP + 4] = dword(incoming["ebp"])

    header = header_of(case)
    base = base_of(case)
    if mutation == "header_written":
        header = b"\x00" * 4 + header[4:]
    if mutation == "base_written":
        base = b"\x00" * 4 + base[4:]
    if mutation == "ret_is_not_4":
        esp = ENTRY_ESP + 4
    else:
        esp = ESP_AFTER_RET
    return {"calls": calls, "header": header, "base": base,
            "registers": registers, "esp": esp, "below": bytes(below),
            "above": above_of(case, mutation), "guard": guard_of(case, mutation)}


MUTATIONS = ("zero_node_uses_the_base", "nonzero_node_uses_the_header",
             "offset_is_not_plus_four", "clamp_is_smallest", "clamp_is_unsigned",
             "clamped_value_missing", "cleanup_call_missing",
             "cleanup_argument_is_the_header", "free_call_missing",
             "free_pointer_is_zero", "free_file_is_not_the_tag",
             "free_line_is_not_minus_two", "free_flags_missing",
             "eax_is_not_the_clamped_value", "ecx_is_not_the_node",
             "edx_clobbered", "ebx_clobbered", "esi_clobbered", "edi_clobbered",
             "ebp_clobbered", "saved_ebp_missing", "free_return_word_missing",
             "free_node_word_missing", "free_tag_word_missing",
             "free_line_word_missing",
             "ret_is_not_4", "node_word_missing", "above_word_written",
             "return_word_written", "header_written", "base_written",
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
    """One emulator running the entry with the cleanup and SMemFree hooked and
    the header, the base and the guard the case seeds."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        if bytes(machine.read(FUNC, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} does not carry the {len(STOCK)} body "
                             f"bytes the oracle rebuilds")
        self.calls = []
        machine.hook(CLEANUP, self.on_cleanup, 0)
        machine.hook(SMEM_FREE, self.on_free, 4)

    def on_cleanup(self, current):
        """The node cleanup is a fastcall on ECX."""
        self.calls.append(("cleanup",
                           (current.mu.reg_read(UC_X86_REG_ECX),)))
        return CLEANUP_RETURN

    def on_free(self, current):
        """SMemFree takes four stack words."""
        self.calls.append(("free", tuple(current.arg(index) for index in range(4))))
        return FREE_RETURN

    def run(self, case):
        """(the node, the seed, an optional patched read)."""
        machine = self.machine
        mu = machine.mu
        (node, seed, patch) = case
        incoming = incoming_of(seed)
        self.calls = []
        mu.mem_write(HEADER, header_of(case))
        mu.mem_write(BASE, base_of(case))
        mu.mem_write(GUARD, pattern(GUARD_SIZE, seed))
        mu.mem_write(ENTRY_ESP - STACK_WINDOW, pattern(STACK_WINDOW, seed))
        mu.mem_write(ENTRY_ESP, pattern(STACK_WINDOW, seed))
        machine.call(FUNC, node, limit=CALL_LIMIT, ecx=HEADER,
                     edx=incoming["edx"],
                     regs=dict((name, incoming[name]) for name in ENTRY_REGISTERS))
        return {"calls": tuple(self.calls),
                "header": bytes(mu.mem_read(HEADER, HEADER_SIZE)),
                "base": bytes(mu.mem_read(BASE, BASE_SIZE)),
                "registers": dict((name, mu.reg_read(REGISTER[name]))
                                  for name in REGISTERS),
                "esp": mu.reg_read(UC_X86_REG_ESP),
                "below": bytes(mu.mem_read(ENTRY_ESP - STACK_WINDOW, STACK_WINDOW)),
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
        want = model(case, mutation)
        for key in want:
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} node=0x{case[0]:x} "
                        f"{key}: {describe(key, got[key], want[key])}")
        eip = rig.machine.mu.reg_read(UC_X86_REG_EIP)
        if eip != emu.RET_MAGIC:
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
    fixed = len(fixed_cases())
    print(f"ok: {max(options.count, fixed)} cases for FUN_{FUNC:08x} {NAME} "
          f"({fixed} of them fixed)")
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