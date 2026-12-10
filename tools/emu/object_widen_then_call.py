# SPDX-License-Identifier: GPL-3.0-or-later
"""The 0x5077f0 widen-then-call adapter of game.exe 1.14d, against a model
transcribed from its disassembly.

Run: cd tools/emu && .venv/bin/python object_widen_then_call.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_005077f0

`FUN_005077f0` (85 bytes, 0x5077f0..0x507845) takes an object in ECX and five
stack words, zeroes a 0x200-byte stack buffer, asks `FUN_00526f20` (`narrow_to_wide`)
to widen 0x100 bytes into it, and then calls `FUN_00506ec0` with the object, the
buffer and its five words. It answers whatever `FUN_00506ec0` answers.

    005077f0  PUSH EBP
    005077f1  MOV EBP,ESP
    005077f3  SUB ESP,0x200
    005077f9  PUSH ESI
    005077fa  PUSH EDI
    005077fb  MOV ESI,dword ptr ECX       ; the object
    005077fd  XOR EAX,EAX
    005077ff  MOV ECX,0x80
    00507804  LEA EDI,[EBP - 0x200]
    0050780a  STOSD.REP ES:EDI            ; 0x200 bytes of zero
    0050780c  PUSH 0x100
    00507811  LEA ECX,[EBP - 0x200]
    00507817  CALL 0x00526f20             ; narrow_to_wide(dst, src, count)
    0050781c  MOV EAX,dword ptr [EBP + 0x18]
    0050781f  MOV ECX,dword ptr [EBP + 0x14]
    00507822  MOV EDX,dword ptr [EBP + 0x10]
    00507825  PUSH EAX
    00507826  MOV EAX,dword ptr [EBP + 0xc]
    00507829  PUSH ECX
    0050782a  MOV ECX,dword ptr [EBP + 0x8]
    0050782d  PUSH EDX
    0050782e  PUSH EAX
    0050782f  PUSH ECX
    00507830  LEA EDX,[EBP - 0x200]
    00507836  MOV ECX,ESI
    00507838  CALL 0x00506ec0
    0050783d  POP EDI
    0050783e  POP ESI
    0050783f  MOV ESP,EBP
    00507841  POP EBP
    00507842  RET 0x14

`narrow_to_wide` (names.tsv) takes its destination in ECX, its source in EDX and
its count on the stack with a `ret 4`; this entry never sets EDX before the call,
so the source is the EDX it was handed. The five pushes run in the order
`+0x18`, `+0x14`, `+0x10`, `+0xc`, `+0x8`, which lays the words back up in their
incoming order for `FUN_00506ec0`. `POP EDI` and `POP ESI` follow the call
directly, so the five words are gone by then and the saved registers land on the
slots the two pushes wrote. `XrefsTo 0x5077f0` on 2026-12-10 lists no reference.
`DumpBytes 0x5077f0 0x507845 85` on 2026-12-10.
`--mutation-check` plants one defect at a time in the model and requires each of
them to be caught. Checks game.exe only.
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

FUNC = 0x5077F0
NAME = "object_widen_then_call"
WIDEN = 0x526F20                           # FUN_00526f20, narrow_to_wide
FORWARD = 0x506EC0                         # FUN_00506ec0, the entry's last call
BUFFER_SIZE = 0x200                        # the stack buffer, zeroed first
WIDEN_COUNT = 0x100                        # the bytes it is asked to widen
FORWARD_RETURN = 0x50783D                  # the address the CALL at 0x507838 left
ARG_COUNT = 5                              # the stack words the entry forwards
FORWARD_ANSWER = 0x2A4C1D07                # what the FUN_00506ec0 stand-in answers
WIDEN_ANSWER = 0x51                        # what the narrow_to_wide stand-in answers
OBJECT = emu.HEAP + 0x100000               # the object in ECX
OBJECT_SIZE = 0x40
SOURCE = emu.HEAP + 0x100400               # the EDX the entry inherits
SOURCE_SIZE = 0x100
GUARD = emu.HEAP + 0x40000                 # a buffer the entry must not touch
GUARD_SIZE = 0x20
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
STOCK = bytes.fromhex("55"                 # PUSH EBP
                      "8bec"               # MOV EBP,ESP
                      "81ec00020000"       # SUB ESP,0x200
                      "56"                 # PUSH ESI
                      "57"                 # PUSH EDI
                      "8bf1"               # MOV ESI,ECX
                      "33c0"               # XOR EAX,EAX
                      "b980000000"         # MOV ECX,0x80
                      "8dbd00feffff"       # LEA EDI,[EBP-0x200]
                      "f3ab"               # STOSD.REP ES:EDI
                      "6800010000"         # PUSH 0x100
                      "8d8d00feffff"       # LEA ECX,[EBP-0x200]
                      "e804f70100"         # CALL 0x526f20
                      "8b4518"             # MOV EAX,[EBP+0x18]
                      "8b4d14"             # MOV ECX,[EBP+0x14]
                      "8b5510"             # MOV EDX,[EBP+0x10]
                      "50"                 # PUSH EAX
                      "8b450c"             # MOV EAX,[EBP+0xc]
                      "51"                 # PUSH ECX
                      "8b4d08"             # MOV ECX,[EBP+0x8]
                      "52"                 # PUSH EDX
                      "50"                 # PUSH EAX
                      "51"                 # PUSH ECX
                      "8d9500feffff"       # LEA EDX,[EBP-0x200]
                      "8bce"               # MOV ECX,ESI
                      "e883f6ffff"         # CALL 0x506ec0
                      "5f"                 # POP EDI
                      "5e"                 # POP ESI
                      "8be5"               # MOV ESP,EBP
                      "5d"                 # POP EBP
                      "c21400")            # RET 0x14
assert len(STOCK) == 0x507845 - FUNC, f"STOCK is {len(STOCK)} bytes"
MASK = 0xFFFFFFFF
CALL_LIMIT = 20000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 4 * (1 + ARG_COUNT)  # the return word and the five arguments
ESP_AFTER_RET = ENTRY_ESP + 4 * (1 + ARG_COUNT)   # the RET 0x14 pops them
FRAME_BASE = ENTRY_ESP - 0x230             # the whole frame the entry builds
FRAME_SIZE = 0x22C                         # up to ENTRY_ESP - 0x8
FWD_RET = 0x0C                             # FRAME_BASE + 0x24, the CALL at 0x507838's word
A1_WORD = 0x10                             # FRAME_BASE + 0x20, the word from [EBP+0x8]
A2_WORD = 0x14
A3_WORD = 0x18
A4_WORD = 0x1C
A5_WORD = 0x20                             # FRAME_BASE + 0x10, the word from [EBP+0x18]
SAVED_EDI = 0x24                           # FRAME_BASE + 0xc
SAVED_ESI = 0x28                           # FRAME_BASE + 0x8
BUFFER = 0x2C                              # FRAME_BASE + 0x4, [EBP-0x200]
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


def model(case, mutation=None):
    """What the entry should leave: the seven registers, `ESP`, the two calls it
    makes, the frame it built, the object, the guard and the stack above it."""
    words, seed = case
    incoming = incoming_of(seed)
    registers = dict(incoming)
    registers["eax"] = FORWARD_ANSWER
    registers["ecx"] = OBJECT
    registers["edx"] = ENTRY_ESP - 0x204          # the buffer, in EDX at the end
    calls = []
    if mutation != "widen_call_missing":
        calls.append(("widen", (
            ENTRY_ESP - 0x204 if mutation != "widen_dst_is_not_the_buffer"
            else ENTRY_ESP - 0x208,
            0 if mutation == "widen_src_is_not_inherited" else SOURCE,
            WIDEN_COUNT if mutation != "widen_count_is_wrong" else 0xFF)))
    if mutation != "forward_call_missing":
        forwarded = list(words)
        if mutation == "forward_arg5_is_dropped":
            forwarded[4] = 0
        calls.append(("forward", (
            0 if mutation == "forward_object_is_not_the_ecx" else OBJECT,
            ENTRY_ESP - 0x204 if mutation != "forward_buffer_is_not_the_same_one"
            else ENTRY_ESP - 0x208, *forwarded)))
    esp = ESP_AFTER_RET
    if mutation == "ret_does_not_pop_the_words":
        esp = ENTRY_ESP + 4
    if mutation == "esi_is_not_the_incoming_one":
        registers["esi"] = OBJECT
    if mutation == "edi_is_not_the_incoming_one":
        registers["edi"] = OBJECT
    if mutation == "eax_is_the_widen_answer":
        registers["eax"] = WIDEN_ANSWER
    if mutation == "ebp_is_not_popped":
        registers["ebp"] = ENTRY_ESP - 4
    for name in REGISTERS:
        if mutation == f"{name}_clobbered":
            registers[name] = 0
    frame = bytearray(pattern(FRAME_SIZE, seed))
    if mutation != "forward_call_site_missing":
        frame[FWD_RET:FWD_RET + 4] = dword(
            0x507840 if mutation == "forward_call_site_is_wrong" else FORWARD_RETURN)
    for index, (offset, word) in enumerate(((A1_WORD, words[0]), (A2_WORD, words[1]),
                                            (A3_WORD, words[2]), (A4_WORD, words[3]),
                                            (A5_WORD, words[4]))):
        if mutation == f"word{index + 1}_missing":
            continue
        frame[offset:offset + 4] = dword(0 if mutation == f"word{index + 1}_is_zeroed"
                                         else word)
    if mutation != "saved_edi_missing":
        frame[SAVED_EDI:SAVED_EDI + 4] = dword(incoming["edi"])
    if mutation != "saved_esi_missing":
        frame[SAVED_ESI:SAVED_ESI + 4] = dword(incoming["esi"])
    if mutation != "buffer_not_zeroed":
        frame[BUFFER:BUFFER + BUFFER_SIZE] = b"\x00" * BUFFER_SIZE
    guard = bytearray(pattern(GUARD_SIZE, seed))
    if mutation == "guard_written":
        guard = bytearray(b"\x00" * 4) + guard[4:]
    above = bytearray(pattern(0x20, seed))
    above[0:4] = (dword(0) if mutation == "return_word_written"
                  else dword(emu.RET_MAGIC))
    for index, word in enumerate(words):
        above[4 + 4 * index:8 + 4 * index] = dword(
            0 if mutation == "argument_words_cleared" else word)
    return {"calls": tuple(calls), "registers": registers, "esp": esp,
            "frame": bytes(frame), "object": bytes(pattern(OBJECT_SIZE, seed)),
            "guard": bytes(guard), "above": bytes(above)}


MUTATIONS = ("widen_call_missing", "widen_dst_is_not_the_buffer",
             "widen_src_is_not_inherited", "widen_count_is_wrong",
             "forward_call_missing", "forward_object_is_not_the_ecx",
             "forward_buffer_is_not_the_same_one", "forward_arg5_is_dropped",
             "forward_call_site_is_wrong", "forward_call_site_missing",
             "word1_missing", "word2_missing", "word3_missing", "word4_missing",
             "word5_missing", "word1_is_zeroed", "word3_is_zeroed",
             "word5_is_zeroed", "saved_edi_missing", "saved_esi_missing",
             "buffer_not_zeroed", "guard_written", "esi_is_not_the_incoming_one",
             "edi_is_not_the_incoming_one", "eax_is_the_widen_answer",
             "ebp_is_not_popped", "ret_does_not_pop_the_words", "eax_clobbered",
             "ebx_clobbered", "ecx_clobbered", "edx_clobbered", "esi_clobbered",
             "edi_clobbered", "ebp_clobbered", "return_word_written",
             "argument_words_cleared")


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
    """One emulator running the entry with the two callees hooked, and the
    object, the source and the guard the case seeds."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        if bytes(machine.read(FUNC, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} does not carry the {len(STOCK)} body "
                             f"bytes the oracle rebuilds")
        self.calls = []
        machine.hook(WIDEN, self.on_widen, 1)
        machine.hook(FORWARD, self.on_forward, ARG_COUNT)

    def on_widen(self, current):
        """narrow_to_wide: the destination in ECX, the source in EDX, the count
        on the stack. It writes nothing, so the buffer stays the zero the entry
        put there."""
        sp = current.mu.reg_read(UC_X86_REG_ESP)
        self.calls.append(("widen", (current.mu.reg_read(UC_X86_REG_ECX),
                                     current.mu.reg_read(UC_X86_REG_EDX),
                                     current.r32(sp + 4))))
        return WIDEN_ANSWER

    def on_forward(self, current):
        """FUN_00506ec0: the object in ECX, the buffer in EDX, five stack words."""
        self.calls.append(("forward", (
            current.mu.reg_read(UC_X86_REG_ECX),
            current.mu.reg_read(UC_X86_REG_EDX),
            *[current.arg(index) for index in range(ARG_COUNT)])))
        return FORWARD_ANSWER

    def run(self, case):
        """(the five stack words, the seed)."""
        machine = self.machine
        mu = machine.mu
        words, seed = case
        incoming = incoming_of(seed)
        self.calls = []
        mu.mem_write(OBJECT, pattern(OBJECT_SIZE, seed))
        mu.mem_write(SOURCE, pattern(SOURCE_SIZE, seed))
        mu.mem_write(GUARD, pattern(GUARD_SIZE, seed))
        mu.mem_write(FRAME_BASE, pattern(FRAME_SIZE, seed))
        mu.mem_write(ENTRY_ESP, pattern(0x20, seed))
        machine.call(FUNC, *words, limit=CALL_LIMIT, ecx=OBJECT, edx=SOURCE,
                     regs=dict((name, incoming[name]) for name in ENTRY_REGISTERS))
        return {"calls": tuple(self.calls), "ended": "return",
                "registers": dict((name, mu.reg_read(REGISTER[name]))
                                  for name in REGISTERS),
                "esp": mu.reg_read(UC_X86_REG_ESP),
                "frame": bytes(mu.mem_read(FRAME_BASE, FRAME_SIZE)),
                "object": bytes(mu.mem_read(OBJECT, OBJECT_SIZE)),
                "guard": bytes(mu.mem_read(GUARD, GUARD_SIZE)),
                "above": bytes(mu.mem_read(ENTRY_ESP, 0x20))}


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
                        f"{tuple(f'{w:#x}' for w in case[0])} "
                        f"{key}: {describe(key, got[key], want[key])}")
        eip = rig.machine.mu.reg_read(UC_X86_REG_EIP)
        if eip != emu.RET_MAGIC:
            return (f"case {number} FUN_{FUNC:08x} did not return: "
                    f"eip=0x{eip:08x}")
    return None


def fixed_cases():
    """Five shapes: five distinct words, the first word zero, the last word zero,
    repeated words, and words that look like pointers into the image."""
    return [((1, 2, 3, 4, 5), 3), ((0, 2, 3, 4, 5), 5), ((1, 2, 3, 4, 0), 7),
            ((7, 7, 7, 7, 7), 11), ((0x6CC837, 0x7BF1B0, 0x401000, 0, MASK), 13)]


def random_case(rng):
    """Five stack words and a seed."""
    words = tuple(rng.choice((0, 1, 2, 0x20, 0x102, 0x6CC837, 0x7BF1B0,
                              rng.getrandbits(24), MASK)) for _ in range(ARG_COUNT))
    return (words, rng.getrandbits(24))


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