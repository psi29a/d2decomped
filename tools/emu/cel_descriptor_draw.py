# SPDX-License-Identifier: GPL-3.0-or-later
"""The 0x47e860 cel descriptor draw of game.exe 1.14d, against a model
transcribed from its disassembly.

Run: cd tools/emu && .venv/bin/python cel_descriptor_draw.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0047e860

`FUN_0047e860` (66 bytes, 0x47e860..0x47e8a1) takes three stack words and leaves
with `RET 0xc`. It zeroes a 0x48 byte local, stores the first stack word at its
`+0` and the dword at `0x7bc964` at its `+0x34`, then calls `FUN_004f6480` with
the local, the second and third stack words, `-1`, 5 and 0.

    0047e860  PUSH EBP
    0047e861  MOV EBP,ESP
    0047e863  SUB ESP,0x48
    0047e866  PUSH 0x48
    0047e868  LEA EAX,[EBP - 0x48]
    0047e86b  PUSH 0x0
    0047e86d  PUSH EAX
    0047e86e  CALL 0x00681ef0           ; memset(local, 0, 0x48)
    0047e873  MOV ECX,dword ptr [0x007bc964]
    0047e879  MOV EAX,dword ptr [EBP + 0x10]
    0047e87c  MOV EDX,dword ptr [EBP + 0x8]
    0047e87f  ADD ESP,0xc
    0047e882  PUSH 0x0
    0047e884  PUSH 0x5
    0047e886  PUSH -0x1
    0047e888  MOV dword ptr [EBP - 0x14],ECX   ; local + 0x34
    0047e88b  MOV ECX,dword ptr [EBP + 0xc]
    0047e88e  PUSH EAX
    0047e88f  MOV dword ptr [EBP - 0x48],EDX   ; local + 0x00
    0047e892  PUSH ECX
    0047e893  LEA EDX,[EBP - 0x48]
    0047e896  PUSH EDX
    0047e897  CALL 0x004f6480           ; the renderer's cel slot, +0x84
    0047e89c  MOV ESP,EBP
    0047e89e  POP EBP
    0047e89f  RET 0xc

`FUN_004f6480` is renderer slot `+0x84`, "a cel in a draw mode"
(video-drivers.md line 202). `0x7bc964` is one of the slider cels
`gamemenu_slider_draw` (FUN_0047e9a0) draws from `0x7bc898..0x7bc978`.
`XrefsTo 0x47e860` on 2026-12-10 lists no reference, call or data.

The observables are the two calls with their words, the 0x48 byte descriptor as
the slot sees it, the seven registers, `ESP`, the 0x20 bytes below and at the
entry `ESP` and a guard buffer. `--mutation-check` plants one defect at a time
in the model and requires each of them to be caught. Checks game.exe only.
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

FUNC = 0x47E860
NAME = "cel_descriptor_draw"
MEMSET = 0x681EF0                       # the CRT memset the local is cleared with
CEL_SLOT = 0x4F6480                     # renderer slot +0x84, a cel in a draw mode
FIELD = 0x7BC964                        # the slider cel the descriptor carries
SLOT_RETURN = 0x51510000                # what FUN_004f6480 answers in the oracle
DESC_SIZE = 0x48
FIELD_OFFSET = 0x34
X_OFFSET = 0xFFFFFFFF                   # the -1 the entry pushes
MODE = 0x5
LAST = 0x0
GUARD = emu.HEAP + 0x40000              # a buffer the entry must not touch
GUARD_SIZE = 0x20
FILL = 0x80                             # the stack the local lands in
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
STOCK = bytes.fromhex("55"              # PUSH EBP
                      "8bec"            # MOV EBP,ESP
                      "83ec48"          # SUB ESP,0x48
                      "6a48"            # PUSH 0x48
                      "8d45b8"          # LEA EAX,[EBP-0x48]
                      "6a00"            # PUSH 0x0
                      "50"              # PUSH EAX
                      "e87d362000"      # CALL FUN_00681ef0
                      "8b0d64c97b00"    # MOV ECX,[0x7bc964]
                      "8b4510"          # MOV EAX,[EBP+0x10]
                      "8b5508"          # MOV EDX,[EBP+0x8]
                      "83c40c"          # ADD ESP,0xc
                      "6a00"            # PUSH 0x0
                      "6a05"            # PUSH 0x5
                      "6aff"            # PUSH -0x1
                      "894dec"          # MOV [EBP-0x14],ECX
                      "8b4d0c"          # MOV ECX,[EBP+0xc]
                      "50"              # PUSH EAX
                      "8955b8"          # MOV [EBP-0x48],EDX
                      "51"              # PUSH ECX
                      "8d55b8"          # LEA EDX,[EBP-0x48]
                      "52"              # PUSH EDX
                      "e8e47b0700"      # CALL FUN_004f6480
                      "8be5"            # MOV ESP,EBP
                      "5d"              # POP EBP
                      "c20c00")         # RET 0xc
assert len(STOCK) == 0x47E8A2 - FUNC, f"STOCK is {len(STOCK)} bytes"
MASK = 0xFFFFFFFF
BYTE_MASK = 0xFF
CALL_LIMIT = 20000
STACK_WINDOW = 0x20
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 16                # the return word plus three stack words
ESP_AFTER_RET = ENTRY_ESP + 4 + 12      # RET 0xc pops the return and the words
EBP_IN_BODY = ENTRY_ESP - 4             # what PUSH EBP leaves in EBP
DESC_AT = EBP_IN_BODY - DESC_SIZE       # the local, EBP - 0x48
FILL_INDEX = FILL - (ENTRY_ESP - DESC_AT)   # where the local starts in the fill
WINDOW_OFFSET = (ENTRY_ESP - STACK_WINDOW) - DESC_AT   # the local part in the window
SAVED_EBP = 28                          # ENTRY_ESP - 0x4, the last word below
FIRST_WORD = 4                          # ENTRY_ESP + 0x4
SECOND_WORD = 8                         # ENTRY_ESP + 0x8
THIRD_WORD = 12                         # ENTRY_ESP + 0xc
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")
REGISTER = {"eax": UC_X86_REG_EAX, "ebx": UC_X86_REG_EBX, "ecx": UC_X86_REG_ECX,
            "edx": UC_X86_REG_EDX, "esi": UC_X86_REG_ESI, "edi": UC_X86_REG_EDI,
            "ebp": UC_X86_REG_EBP}


def pattern(size, seed):
    """A block with no zero byte in it, so a written 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return struct.pack("<I", value & MASK)


def fill_of(seed):
    """The 0x80 bytes the rig leaves below the entry ESP."""
    return pattern(FILL, seed)


def incoming_of(seed):
    """The registers the entry sees."""
    low = seed & 0xFFFF
    return {"eax": 0x1A000000 + low, "ebx": 0x2B000000 + low,
            "ecx": 0x3C000000 + low, "edx": 0x4D000000 + low,
            "esi": 0x5E000000 + low, "edi": 0x6F000000 + low,
            "ebp": 0x7FFE0000 + low}


def fixed_cases():
    """Five shapes: all zero words, a handle in the field, words whose halves
    differ, a field of all ones and a single bit in each word."""
    return [(0, 0, 0, 0, 31),
            (0x11223344, 0x55667788, 0x99AABBCC, emu.HEAP + 0x700000, 32),
            (0xFFFFFFFF, 0, 0x80000000, 0xFFFFFFFF, 33),
            (0x0000FFFF, 0xFFFF0000, 0x1234, 0x7BC000, 34),
            (1, 2, 3, emu.HEAP + 0x710000, 35)]


def random_case(rng):
    """Three stack words and the slider cel the descriptor carries."""
    return (rng.getrandbits(32), rng.getrandbits(32), rng.getrandbits(32),
            rng.choice((0, emu.HEAP + 0x700000, rng.getrandbits(31))),
            rng.getrandbits(24))


def descriptor_of(case, mutation):
    """The 0x48 bytes the local holds when the slot is called."""
    (first, second, third, field, seed) = case
    if mutation in ("local_not_zeroed", "memset_call_missing"):
        local = bytearray(fill_of(seed)[FILL_INDEX:FILL_INDEX + DESC_SIZE])
    elif mutation == "memset_value_is_ff":
        local = bytearray(bytes([0xFF]) * DESC_SIZE)
    else:
        local = bytearray(DESC_SIZE)
    if mutation == "memset_count_is_0x40":
        local = bytearray(fill_of(seed)[FILL_INDEX:FILL_INDEX + DESC_SIZE])
        local[:0x40] = bytes(0x40)
    if mutation == "first_word_missing":
        pass
    elif mutation == "first_word_is_the_second":
        local[0:4] = dword(second)
    else:
        local[0:4] = dword(first)
    if mutation == "field_word_missing":
        pass
    elif mutation == "field_offset_is_0x30":
        local[0x30:0x34] = dword(field)
    elif mutation == "field_is_the_first_word":
        local[FIELD_OFFSET:FIELD_OFFSET + 4] = dword(first)
    elif mutation == "field_is_the_second_word":
        local[FIELD_OFFSET:FIELD_OFFSET + 4] = dword(second)
    elif mutation == "field_is_zero":
        pass
    else:
        local[FIELD_OFFSET:FIELD_OFFSET + 4] = dword(field)
    return bytes(local)


def calls_of(case, mutation):
    """The two calls, in the order the entry makes them."""
    (first, second, third, field, seed) = case
    calls = []
    count = 0x40 if mutation == "memset_count_is_0x40" else DESC_SIZE
    value = 0xFF if mutation == "memset_value_is_ff" else 0x0
    if mutation != "memset_call_missing":
        calls.append(("memset", (DESC_AT, value, count)))
    words = [DESC_AT, second, third, X_OFFSET, MODE, LAST]
    if mutation == "slot_x_offset_is_zero":
        words[3] = 0
    elif mutation == "slot_mode_is_six":
        words[4] = 6
    elif mutation == "slot_last_word_is_one":
        words[5] = 1
    elif mutation == "slot_words_swapped":
        words[1], words[2] = words[2], words[1]
    if mutation != "slot_call_missing":
        calls.append(("slot", tuple(words)))
    return tuple(calls)


def model(case, mutation=None):
    """What the entry should leave: the two calls, the descriptor, the registers,
    ESP, the two stack windows and the guard."""
    (first, second, third, field, seed) = case
    incoming = incoming_of(seed)
    registers = dict(incoming)

    registers["eax"] = (third if mutation == "slot_call_missing" else
                        (0x13579BDF if mutation == "eax_is_not_the_slot_answer"
                         else SLOT_RETURN))
    registers["ebx"] = 0 if mutation == "ebx_clobbered" else incoming["ebx"]
    registers["ecx"] = (0 if mutation == "ecx_clobbered" else
                        (first if mutation == "ecx_is_the_first_word"
                         else second))
    registers["edx"] = (0 if mutation == "edx_clobbered" else
                        (EBP_IN_BODY if mutation == "edx_is_the_frame"
                         else DESC_AT))
    registers["esi"] = 0 if mutation == "esi_clobbered" else incoming["esi"]
    registers["edi"] = 0 if mutation == "edi_clobbered" else incoming["edi"]
    registers["ebp"] = 0 if mutation == "ebp_clobbered" else incoming["ebp"]

    below = bytearray(fill_of(seed)[FILL - STACK_WINDOW:FILL])
    local = descriptor_of(case, mutation)
    for index in range(STACK_WINDOW - 4):
        below[index:index + 4] = local[WINDOW_OFFSET + index:
                                       WINDOW_OFFSET + index + 4]
    if mutation != "saved_ebp_missing":
        below[SAVED_EBP:SAVED_EBP + 4] = dword(incoming["ebp"])

    above = bytearray(pattern(STACK_WINDOW, seed))
    above[0:4] = dword(emu.RET_MAGIC)
    if mutation != "above_first_missing":
        above[FIRST_WORD:FIRST_WORD + 4] = dword(first)
    if mutation != "above_second_missing":
        above[SECOND_WORD:SECOND_WORD + 4] = dword(second)
    if mutation != "above_third_missing":
        above[THIRD_WORD:THIRD_WORD + 4] = dword(third)
    if mutation == "above_written":
        above[0:4] = dword(0)

    guard = pattern(GUARD_SIZE, seed)
    if mutation == "guard_written":
        guard = b"\x00" * 4 + guard[4:]

    if mutation == "ret_is_not_c":
        esp = ENTRY_ESP + 4
    elif mutation == "esp_off_by_four":
        esp = ESP_AFTER_RET + 4
    else:
        esp = ESP_AFTER_RET
    return {"calls": calls_of(case, mutation),
            "local": None if mutation == "slot_call_missing" else local,
            "registers": dict((name, registers[name]) for name in REGISTERS),
            "esp": esp, "below": bytes(below), "above": bytes(above),
            "guard": bytes(guard)}


MUTATIONS = ("local_not_zeroed", "memset_call_missing", "memset_count_is_0x40",
             "memset_value_is_ff", "slot_call_missing", "first_word_missing",
             "first_word_is_the_second", "field_word_missing",
             "field_offset_is_0x30", "field_is_the_first_word",
             "field_is_the_second_word", "field_is_zero",
             "slot_x_offset_is_zero", "slot_mode_is_six", "slot_last_word_is_one",
             "slot_words_swapped", "eax_is_not_the_slot_answer",
             "ebx_clobbered", "ecx_clobbered", "ecx_is_the_first_word",
             "edx_clobbered", "edx_is_the_frame", "esi_clobbered",
             "edi_clobbered", "ebp_clobbered", "saved_ebp_missing",
             "above_first_missing", "above_second_missing",
             "above_third_missing", "ret_is_not_c", "esp_off_by_four",
             "above_written", "guard_written")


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
    """One emulator running the entry with the memset and the cel slot hooked
    and the slider cel the case seeds."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        if bytes(machine.read(FUNC, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} does not carry the {len(STOCK)} body "
                             f"bytes the oracle rebuilds")
        self.calls = []
        self.local = None
        machine.hook(MEMSET, self.on_memset, 0)
        machine.hook(CEL_SLOT, self.on_slot, 6)   # RET 0x18 pops the six words

    def on_memset(self, current):
        """FUN_00681ef0: the destination, the byte and the count."""
        dst = current.arg(0)
        value = current.arg(1) & BYTE_MASK
        count = current.arg(2)
        self.calls.append(("memset", (dst, current.arg(1), count)))
        if 0 < count <= DESC_SIZE * 4:
            self.machine.mu.mem_write(dst, bytes([value]) * count)
        return 0

    def on_slot(self, current):
        """FUN_004f6480: the six words, and the descriptor as it stands."""
        words = tuple(current.arg(index) for index in range(6))
        self.calls.append(("slot", words))
        self.local = bytes(self.machine.read(words[0], DESC_SIZE))
        return SLOT_RETURN

    def run(self, case):
        """(the three stack words, the slider cel, the seed)."""
        machine = self.machine
        mu = machine.mu
        (first, second, third, field, seed) = case
        incoming = incoming_of(seed)
        self.calls = []
        self.local = None
        mu.mem_write(FIELD, dword(field))
        mu.mem_write(GUARD, pattern(GUARD_SIZE, seed))
        mu.mem_write(ENTRY_ESP - FILL, fill_of(seed))
        mu.mem_write(ENTRY_ESP, pattern(STACK_WINDOW, seed))
        machine.call(FUNC, first, second, third, limit=CALL_LIMIT,
                     regs=dict((name, incoming[name]) for name in REGISTERS))
        return {"calls": tuple(self.calls), "local": self.local,
                "registers": dict((name, mu.reg_read(REGISTER[name]))
                                  for name in REGISTERS),
                "esp": mu.reg_read(UC_X86_REG_ESP),
                "below": bytes(mu.mem_read(ENTRY_ESP - STACK_WINDOW,
                                           STACK_WINDOW)),
                "above": bytes(mu.mem_read(ENTRY_ESP, STACK_WINDOW)),
                "guard": bytes(mu.mem_read(GUARD, GUARD_SIZE))}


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
                return (f"case {number} FUN_{FUNC:08x} first=0x{case[0]:08x} "
                        f"second=0x{case[1]:08x} field=0x{case[3]:08x} "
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