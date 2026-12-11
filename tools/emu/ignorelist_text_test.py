# SPDX-License-Identifier: GPL-3.0-or-later
"""The 0x60fd50 ignore-list text test of game.exe 1.14d, against a model
transcribed from its disassembly.

Run: cd tools/emu && .venv/bin/python ignorelist_text_test.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0060fd50

`FUN_0060fd50` (59 bytes, 0x60fd50..0x60fd88) is fastcall with one stack word
and ends on `RET 0x4`: `ECX` the object and the text at `[EBP+0x8]`. Its two
callees are the vtable slot 8 method and `FUN_0060f8b0`
(`ignorelist_find`, chat-ignorelist.md line 376), and it answers 0 or 1. Three
guards answer 0 before the list is consulted: a null text, an empty text and a
zero answer from the slot 8 method.

    0060fd50  PUSH EBP
    0060fd51  MOV EBP,ESP
    0060fd53  PUSH ESI
    0060fd54  MOV ESI,[EBP + 0x8]          ; the text
    0060fd57  TEST ESI,ESI
    0060fd59  PUSH EDI
    0060fd5a  MOV EDI,ECX                  ; the object
    0060fd5c  JZ 0x0060fd83                ; a null text
    0060fd5e  CMP byte ptr [ESI],0x0
    0060fd61  JZ 0x0060fd83                ; an empty text
    0060fd63  MOV EAX,[EDI]                ; the vtable
    0060fd65  MOV EDX,[EAX + 0x20]         ; slot 8
    0060fd68  CALL EDX                     ; thiscall, no stack word
    0060fd6a  TEST EAX,EAX
    0060fd6c  JZ 0x0060fd83                ; the method said no
    0060fd6e  PUSH ESI
    0060fd6f  LEA ECX,[EDI + 0x4]          ; the list hangs off +0x4
    0060fd72  CALL 0x0060f8b0              ; ignorelist_find, thiscall, RET 4
    0060fd77  NEG EAX
    0060fd79  SBB EAX,EAX
    0060fd7b  POP EDI
    0060fd7c  NEG EAX                      ; 1 when the lookup hit, else 0
    0060fd7e  POP ESI
    0060fd7f  POP EBP
    0060fd80  RET 0x4
    0060fd83  POP EDI
    0060fd84  XOR EAX,EAX
    0060fd86  POP ESI
    0060fd87  POP EBP
    0060fd88  RET 0x4

`NEG EAX; SBB EAX,EAX; NEG EAX` turns the lookup into `(value != 0)`.
`XrefsTo 0x60fd50` on 2026-12-10 lists two calls, both in `FUN_00610380`, at
`0x610450` and `0x610482`: that caller runs the same null/empty and slot 8
guards on its own object first, then asks this entry about two local buffers
and answers 1 when one of them passes.

The vtable and `ignorelist_find` are replaced, so a run claims both calls with
the object and the vtable it read, the list pointer and the text word, the two
words the entry leaves at `[EBP-0x8]` and `[EBP-0xC]`, `ESP`, the 0x20 bytes
below and at the entry `ESP`, the object and vtable buffers it must not write,
a heap buffer it must not touch, and the six registers. `--mutation-check`
plants one defect at a time in the model and requires each of them to be
caught. Checks game.exe only.
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn import x86_const
from unicorn.x86_const import (UC_X86_REG_ECX, UC_X86_REG_EIP, UC_X86_REG_ESP)

import emu

FUNC = 0x60FD50
NAME = "ignorelist_text_test"
FIND = 0x60F8B0                           # ignorelist_find, thiscall RET 4
SLOT = emu.STUB + 0xF000                  # the fake vtable slot 8
SLOT_TWO = emu.STUB + 0xF010              # the second vtable's slot 8
VTABLE = emu.HEAP + 0x40000               # the vtable OBJECT names
VTABLE_TWO = emu.HEAP + 0x41000           # the vtable OBJECT_TWO names
OBJECT = emu.HEAP + 0x50000               # the object ECX names
OBJECT_TWO = emu.HEAP + 0x51000           # the second object
OBJECT_SIZE = 0x40
VTABLE_SIZE = 0x40
TEXT = emu.HEAP + 0x52000                 # a two-letter text
TEXT_TWO = emu.HEAP + 0x53000             # a one-letter text
EMPTY = emu.HEAP + 0x54000                # a text whose first byte is 0
GUARD = emu.HEAP + 0x70000                # a buffer the entry must not touch
GUARD_SIZE = 0x40
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
STOCK = bytes.fromhex("558bec"            # PUSH EBP, MOV EBP,ESP
                      "56"                # PUSH ESI
                      "8b7508"            # MOV ESI,[EBP+0x8]
                      "85f6"              # TEST ESI,ESI
                      "57"                # PUSH EDI
                      "8bf9"              # MOV EDI,ECX
                      "7425"              # JZ 0x60fd83
                      "803e00"            # CMP byte ptr [ESI],0x0
                      "7420"              # JZ 0x60fd83
                      "8b07"              # MOV EAX,[EDI]
                      "8b5020"            # MOV EDX,[EAX+0x20]
                      "ffd2"              # CALL EDX
                      "85c0"              # TEST EAX,EAX
                      "7415"              # JZ 0x60fd83
                      "56"                # PUSH ESI
                      "8d4f04"            # LEA ECX,[EDI+0x4]
                      "e839fbffff"        # CALL FUN_0060f8b0
                      "f7d8"              # NEG EAX
                      "1bc0"              # SBB EAX,EAX
                      "5f"                # POP EDI
                      "f7d8"              # NEG EAX
                      "5e"                # POP ESI
                      "5d"                # POP EBP
                      "c20400"            # RET 0x4
                      "5f"                # POP EDI
                      "33c0"              # XOR EAX,EAX
                      "5e"                # POP ESI
                      "5d"                # POP EBP
                      "c20400")           # RET 0x4
MASK = 0xFFFFFFFF
CALL_LIMIT = 1000
STACK_WINDOW = 0x20
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 8                   # the return word and the text word
ESP_AFTER_RET = ENTRY_ESP + 8             # RET 0x4 pops both
SAVED_EBP = 28                            # ENTRY_ESP - 0x4
SAVED_ESI = 24                            # ENTRY_ESP - 0x8
SAVED_EDI = 20                            # ENTRY_ESP - 0xc
PUSHED_TEXT = 16                          # ENTRY_ESP - 0x10
FIND_WORD = 12                            # ENTRY_ESP - 0x14
VTABLE_RETURN = 0x0060FD6A                # the word the CALL EDX pushes
FIND_RETURN = 0x0060FD77                  # the word the CALL FUN_0060f8b0 pushes
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")


def pattern(size, seed):
    """A buffer with no zero byte in it, so a written 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return struct.pack("<I", value & MASK)


def incoming_of(seed):
    """The registers the entry sees; ECX and EDX are overwritten by
    entry_registers."""
    low = seed & 0xFFFF
    return {"eax": 0x1A000000 + low, "ebx": 0x2B000000 + low,
            "ecx": 0x3C000000 + low, "edx": 0x4D000000 + low,
            "esi": 0x5E000000 + low, "edi": 0x6F000000 + low,
            "ebp": 0x7FFE0000 + low}


def entry_registers(object_at, text_at):
    """The one register argument: ECX the object. The text rides on the stack."""
    return {"ecx": object_at}


TEXTS = {TEXT: b"ab\x00" + b"\x00" * 0x1C,
         TEXT_TWO: b"z\x00" + b"\x00" * 0x1D,
         EMPTY: b"\x00" * 0x20}


def text_byte(text_at, index):
    """The byte at index in the text the rig seeded, 0 past its end."""
    block = TEXTS.get(text_at, b"")
    return block[index] if index < len(block) else 0


def vtable_of(object_at):
    """The vtable the object's first dword names."""
    return VTABLE_TWO if object_at == OBJECT_TWO else VTABLE


def slot_of(vtable):
    """The slot 8 target inside a vtable."""
    return SLOT_TWO if vtable == VTABLE_TWO else SLOT


def fixed_cases():
    """Six shapes: a hit, a null text, an empty text, a slot 8 that says no, a
    miss and a second object with a second text."""
    return [(OBJECT, TEXT, 1, 0x11111111, 0x22222222),
            (OBJECT, 0, 2, 0x33333333, 0x44444444),
            (OBJECT, EMPTY, 3, 0x55555555, 0x66666666),
            (OBJECT, TEXT, 4, 0, 0x77777777),
            (OBJECT_TWO, TEXT, 5, 0x88888888, 0),
            (OBJECT, TEXT_TWO, 6, 1, 1)]


def random_case(rng):
    """An object, a text (often null or empty) and the two answers."""
    object_at = rng.choice((OBJECT, OBJECT, OBJECT_TWO))
    text_at = rng.choice((TEXT, TEXT, TEXT_TWO, EMPTY, 0))
    slot_answer = rng.choice((0, 1, rng.getrandbits(32)))
    find_answer = rng.choice((0, 1, rng.getrandbits(32)))
    return (object_at, text_at, rng.getrandbits(24), slot_answer, find_answer)


def model(case, mutation=None):
    """What the entry should leave: the calls, the registers, ESP, the two stack
    windows, the object and vtable buffers and the guard."""
    (object_at, text_at, seed, slot_answer, find_answer) = case
    incoming = incoming_of(seed)
    registers = dict(incoming)
    registers.update(entry_registers(object_at, text_at))

    vtable = vtable_of(object_at)
    if mutation == "vtable_is_the_object":
        vtable = object_at

    null_text = text_at == 0
    if mutation == "text_test_inverted":
        null_text = not null_text
    empty = text_byte(text_at, 0) == 0
    if mutation == "empty_test_inverted":
        empty = not empty
    if mutation == "empty_test_reads_plus_1":
        empty = text_byte(text_at, 1) == 0

    ran_slot = not (null_text or empty)
    if mutation == "slot_call_skipped":
        ran_slot = False
    accepted = slot_answer != 0
    if mutation == "slot_result_dropped":
        accepted = True
    if mutation == "slot_answer_test_inverted":
        accepted = not accepted
    ran_find = ran_slot and accepted

    calls = []
    if ran_slot:
        calls.append(("slot_two" if vtable == VTABLE_TWO else "slot",
                      (object_at, vtable)))
    if ran_find:
        self_at = object_at + 4
        if mutation == "find_object_is_not_plus_4":
            self_at = object_at
        at = text_at
        if mutation == "find_argument_is_the_second_word":
            at = text_at + 4
        elif mutation == "find_argument_is_zero":
            at = 0
        calls.append(("find", (self_at, at)))
    if mutation == "find_not_called":
        calls = [entry for entry in calls if entry[0] != "find"]

    answer = 0
    if ran_find:
        answer = 1 if (find_answer & MASK) else 0
        if mutation == "answer_is_the_find_value":
            answer = find_answer
        elif mutation == "answer_is_one":
            answer = 1
        elif mutation == "answer_is_zero":
            answer = 0
        elif mutation == "answer_is_the_text":
            answer = text_at
    registers["eax"] = answer

    slot_at = slot_of(vtable_of(object_at))
    if mutation == "slot_is_not_plus_0x20":
        slot_at += 4
    registers["edx"] = slot_at if ran_slot else incoming["edx"]
    if mutation == "edx_keeps_the_incoming":
        registers["edx"] = incoming["edx"]
    registers["ecx"] = (object_at + 4) if ran_find else object_at
    for name in ("ebx", "esi", "edi"):
        if mutation == name + "_clobbered":
            registers[name] = 0
    if mutation == "ecx_clobbered":
        registers["ecx"] = 0
    if mutation == "edx_clobbered":
        registers["edx"] = 0
    if mutation == "ebp_not_restored":
        registers["ebp"] = ENTRY_ESP - 4

    below = bytearray(pattern(STACK_WINDOW, seed))
    if mutation != "saved_ebp_missing":
        below[SAVED_EBP:SAVED_EBP + 4] = dword(incoming["ebp"])
    if mutation != "saved_esi_missing":
        below[SAVED_ESI:SAVED_ESI + 4] = dword(incoming["esi"])
    if mutation != "saved_edi_missing":
        below[SAVED_EDI:SAVED_EDI + 4] = dword(incoming["edi"])

    pushed = None
    if ran_find:
        pushed = object_at if mutation == "pushed_text_is_the_object" else text_at
        if mutation == "pushed_text_missing":
            pushed = None
    elif ran_slot:
        pushed = (VTABLE_RETURN + 5 if mutation == "call_word_is_five_off"
                  else VTABLE_RETURN)
    if pushed is not None:
        below[PUSHED_TEXT:PUSHED_TEXT + 4] = dword(pushed)

    if ran_find:
        word = (FIND_RETURN + 5 if mutation == "find_word_is_five_off"
                else FIND_RETURN)
        if mutation != "find_word_missing":
            below[FIND_WORD:FIND_WORD + 4] = dword(word)
    if mutation == "below_written":
        below[0:4] = dword(0)

    above = bytearray(pattern(STACK_WINDOW, seed))
    above[0:4] = dword(emu.RET_MAGIC)
    above[4:8] = dword(text_at)
    if mutation == "above_written":
        above[0:4] = dword(0)

    guard = pattern(GUARD_SIZE, seed)
    if mutation == "guard_written":
        guard = b"\x00" * 4 + guard[4:]

    object_buf = dword(vtable) + pattern(OBJECT_SIZE - 4, seed)
    if mutation == "object_written":
        object_buf = dword(0) + pattern(OBJECT_SIZE - 4, seed)

    vtable_buf = bytearray(pattern(VTABLE_SIZE, seed))
    vtable_buf[0x20:0x24] = dword(slot_of(vtable_of(object_at)))
    if mutation == "vtable_written":
        vtable_buf[0x20:0x24] = dword(0)

    esp = ENTRY_ESP + 4 if mutation == "esp_off_by_four" else ESP_AFTER_RET
    return {"calls": tuple(calls),
            "registers": dict((n, registers[n]) for n in REGISTERS),
            "esp": esp, "below": bytes(below), "above": bytes(above),
            "guard": guard, "object": object_buf,
            "vtable": bytes(vtable_buf)}


MUTATIONS = ("text_test_inverted", "empty_test_inverted",
             "empty_test_reads_plus_1", "slot_call_skipped",
             "slot_answer_test_inverted", "slot_result_dropped",
             "vtable_is_the_object", "slot_is_not_plus_0x20",
             "find_not_called", "find_object_is_not_plus_4",
             "find_argument_is_zero", "find_argument_is_the_second_word",
             "answer_is_the_find_value", "answer_is_one", "answer_is_zero",
             "answer_is_the_text", "ebx_clobbered", "ecx_clobbered",
             "edx_clobbered", "esi_clobbered", "edi_clobbered",
             "ebp_not_restored", "saved_ebp_missing", "saved_esi_missing",
             "saved_edi_missing", "pushed_text_missing",
             "pushed_text_is_the_object", "call_word_is_five_off",
             "find_word_missing", "find_word_is_five_off", "esp_off_by_four",
             "below_written", "above_written", "guard_written",
             "object_written", "vtable_written", "edx_keeps_the_incoming")


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if key == "registers":
        for name in want:
            if got[name] != want[name]:
                return (f"{name}: got=0x{got[name]:08x} want=0x{want[name]:08x}")
        return "registers differ but no field does"
    if key == "calls":
        return f"got={got!r} want={want!r}"
    if isinstance(got, int) and isinstance(want, int):
        return f"got=0x{got:08x} want=0x{want:08x}"
    for index in range(min(len(got), len(want))):
        if got[index] != want[index]:
            return (f"first difference at +0x{index:x}: got=0x{got[index]:02x} "
                    f"want=0x{want[index]:02x} (length {len(got)}/{len(want)})")
    return f"length got={len(got)} want={len(want)}"


class Rig:
    """One emulator with the vtable slot and the list lookup replaced."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        if bytes(machine.read(FUNC, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} does not carry the {len(STOCK)} body "
                             f"bytes the oracle rebuilds")
        self.calls = []
        self.slot_answer = 0
        self.find_answer = 0
        machine.slots[SLOT] = ("slot8", self.on_slot)
        machine.slots[SLOT_TWO] = ("slot8_two", self.on_slot_two)
        machine.hook(FIND, self.on_find, 1)

    def on_slot(self, current):
        """The first vtable's slot 8 method."""
        return self._slot(current, "slot")

    def on_slot_two(self, current):
        """The second vtable's slot 8 method."""
        return self._slot(current, "slot_two")

    def _slot(self, current, label):
        """The object the slot was entered with and the vtable the entry read."""
        object_at = current.mu.reg_read(UC_X86_REG_ECX)
        self.calls.append((label, (object_at, current.r32(object_at))))
        return (self.slot_answer, 0)

    def on_find(self, current):
        """ignorelist_find: the list pointer and the text word."""
        self.calls.append(("find", (current.mu.reg_read(UC_X86_REG_ECX),
                                    current.arg(0))))
        return self.find_answer

    def run(self, case):
        """(the object, the text, the seed, the slot answer, the lookup answer)."""
        machine = self.machine
        mu = machine.mu
        (object_at, text_at, seed, slot_answer, find_answer) = case
        registers = dict(incoming_of(seed))
        registers.update(entry_registers(object_at, text_at))
        for at, vtable in ((OBJECT, VTABLE), (OBJECT_TWO, VTABLE_TWO)):
            mu.mem_write(at, dword(vtable) + pattern(OBJECT_SIZE - 4, seed))
        for at, slot in ((VTABLE, SLOT), (VTABLE_TWO, SLOT_TWO)):
            block = bytearray(pattern(VTABLE_SIZE, seed))
            block[0x20:0x24] = dword(slot)
            mu.mem_write(at, bytes(block))
        for at, block in TEXTS.items():
            mu.mem_write(at, block)
        mu.mem_write(GUARD, pattern(GUARD_SIZE, seed))
        mu.mem_write(ENTRY_ESP - STACK_WINDOW, pattern(STACK_WINDOW, seed))
        mu.mem_write(ENTRY_ESP, pattern(STACK_WINDOW, seed))
        self.calls = []
        self.slot_answer = slot_answer
        self.find_answer = find_answer
        machine.call(FUNC, text_at, limit=CALL_LIMIT, regs=registers)
        return {"calls": tuple(self.calls),
                "registers": dict(
                    (name, mu.reg_read(getattr(x86_const,
                                               "UC_X86_REG_" + name.upper())))
                    for name in REGISTERS),
                "esp": mu.reg_read(UC_X86_REG_ESP),
                "below": bytes(mu.mem_read(ENTRY_ESP - STACK_WINDOW,
                                           STACK_WINDOW)),
                "above": bytes(mu.mem_read(ENTRY_ESP, STACK_WINDOW)),
                "guard": bytes(mu.mem_read(GUARD, GUARD_SIZE)),
                "object": bytes(mu.mem_read(object_at, OBJECT_SIZE)),
                "vtable": bytes(mu.mem_read(vtable_of(object_at),
                                             VTABLE_SIZE))}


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
                return (f"case {number} FUN_{FUNC:08x} seed=0x{case[2]:08x} "
                        f"object=0x{case[0]:08x} text=0x{case[1]:08x} "
                        f"slot=0x{case[3]:08x} find=0x{case[4]:08x} "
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
            if not message:
                raise SystemExit(f"MUTATION NOT CAUGHT: {name}")
            print(f"caught FUN_{FUNC:08x}.{name}: {message}")
        print(f"ok: {len(MUTATIONS)} mutations caught for FUN_{FUNC:08x}")


if __name__ == "__main__":
    main()