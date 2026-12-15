# SPDX-License-Identifier: GPL-3.0-or-later
"""The 0x41c2f0 heap node list push of game.exe 1.14d, against a model
transcribed from its disassembly.

Run: cd tools/emu && .venv/bin/python heap_node_list_push.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0041c2f0

`FUN_0041c2f0` (66 bytes, 0x41c2f0..0x41c331) takes three stack words and leaves
with `RET 0xc`. It calls `FUN_0041c1a0`, takes a 12 byte block from the process
heap with flags 4, writes the first stack word's low half at `+0`, the second at
`+4` and the current head of `0x7790e8` at `+8`, makes that block the new head,
calls `FUN_0041c1e0` and answers 1.

    0041c2f0  PUSH EBP
    0041c2f1  MOV EBP,ESP
    0041c2f3  CALL 0x0041c1a0
    0041c2f8  PUSH 0xc                  ; the block size, 12
    0041c2fa  PUSH 0x4                  ; the HeapAlloc flags
    0041c2fc  CALL dword ptr [0x006cc31c] ; GetProcessHeap
    0041c302  PUSH EAX                  ; the heap handle
    0041c303  CALL dword ptr [0x006cc318] ; HeapAlloc(handle, 4, 12)
    0041c309  MOV CX,word ptr [EBP + 0x8]   ; the first stack word, low half
    0041c30d  MOV EDX,dword ptr [EBP + 0xc] ; the second stack word
    0041c310  MOV word ptr [EAX],CX
    0041c313  MOV dword ptr [EAX + 0x4],EDX
    0041c316  MOV ECX,dword ptr [0x007790e8] ; the current head
    0041c31c  MOV dword ptr [EAX + 0x8],ECX
    0041c31f  MOV [0x007790e8],EAX      ; the new head
    0041c324  CALL 0x0041c1e0
    0041c329  MOV EAX,0x1
    0041c32e  POP EBP
    0041c32f  RET 0xc

`XrefsTo 0x41c2f0` on 2026-12-10 lists one caller, `FUN_00451330`
(`lng_dll_load`, names.tsv), which passes `(0xfff, dll, 0)`. The two pushes
before `GetProcessHeap` are the flags and the size `HeapAlloc` reads once the
handle is pushed over them, and `RET 0xc` drops those three words with the
caller's own. The observables are the four calls, the 12 byte block, the head at
`0x7790e8`, the seven registers, `ESP`, the 0x20 bytes below and at the entry
`ESP` and a guard buffer. `--mutation-check` plants one defect at a time in the
model and requires each of them to be caught. Checks game.exe only.
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn import x86_const
from unicorn.x86_const import (UC_X86_REG_EIP, UC_X86_REG_ESP)

import emu

FUNC = 0x41C2F0
NAME = "heap_node_list_push"
PRE_CALL = 0x41C1A0                     # the 61 byte call before the allocation
POST_CALL = 0x41C1E0                    # the 12 byte call after the head store
HEAP_IAT = 0x6CC31C                     # KERNEL32 GetProcessHeap
ALLOC_IAT = 0x6CC318                    # KERNEL32 HeapAlloc
HEAD = 0x7790E8                         # the list head the block joins
FLAGS = 0x4                             # the HeapAlloc flags the two pushes carry
SIZE = 0xc                              # the block size, 12 bytes
HEAP_HANDLE = emu.HEAP + 0x500000       # the handle GetProcessHeap answers
RECORD_AT = emu.HEAP + 0x300000         # the block HeapAlloc answers
RECORD_SIZE = 0x20
GUARD = emu.HEAP + 0x40000              # a buffer the entry must not touch
POST_RETURN = 0x41C329                  # the address the POST_CALL's CALL left
ALLOC_RETURN = 0x41C309                 # the address the HeapAlloc CALL left
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
STOCK = bytes.fromhex("55"                # PUSH EBP
                      "8bec"              # MOV EBP,ESP
                      "e8a8feffff"        # CALL FUN_0041c1a0
                      "6a0c"              # PUSH 0xc
                      "6a04"              # PUSH 0x4
                      "ff151cc36c00"      # CALL dword ptr [0x6cc31c]
                      "50"                # PUSH EAX
                      "ff1518c36c00"      # CALL dword ptr [0x6cc318]
                      "668b4d08"          # MOV CX,[EBP+0x8]
                      "8b550c"            # MOV EDX,[EBP+0xc]
                      "668908"            # MOV word ptr [EAX],CX
                      "895004"            # MOV dword ptr [EAX+0x4],EDX
                      "8b0de8907700"      # MOV ECX,[0x7790e8]
                      "894808"            # MOV dword ptr [EAX+0x8],ECX
                      "a3e8907700"        # MOV dword ptr [0x7790e8],EAX
                      "e8b7feffff"        # CALL FUN_0041c1e0
                      "b801000000"        # MOV EAX,0x1
                      "5d"                # POP EBP
                      "c20c00")           # RET 0xc
assert len(STOCK) == 0x41C332 - FUNC, f"STOCK is {len(STOCK)} bytes"
MASK = 0xFFFFFFFF
BYTE_MASK = 0xFF
WORD_MASK = 0xFFFF
CALL_LIMIT = 20000
STACK_WINDOW = 0x20
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 16                 # the return word plus three stack words
ESP_AFTER_RET = ENTRY_ESP + 4 + 12       # RET 0xc pops the return and the words
SAVED_EBP = 28                           # ENTRY_ESP - 0x4
POST_RETURN_WORD = 24                    # ENTRY_ESP - 0x8
FLAGS_WORD = 20                          # ENTRY_ESP - 0xc
HANDLE_WORD = 16                         # ENTRY_ESP - 0x10
ALLOC_RETURN_WORD = 12                   # ENTRY_ESP - 0x14
FIRST_WORD = 4                           # ENTRY_ESP + 0x4
SECOND_WORD = 8                          # ENTRY_ESP + 0x8
THIRD_WORD = 12                          # ENTRY_ESP + 0xc
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")


def pattern(size, seed):
    """A block with no zero byte in it, so a written 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return struct.pack("<I", value & MASK)


def incoming_of(seed):
    """The registers the entry sees."""
    low = seed & 0xFFFF
    return {"eax": 0x1A000000 + low, "ebx": 0x2B000000 + low,
            "ecx": 0x3C000000 + low, "edx": 0x4D000000 + low,
            "esi": 0x5E000000 + low, "edi": 0x6F000000 + low,
            "ebp": 0x7FFE0000 + low}


def record_at_of(seed):
    """The block address this case's HeapAlloc answers."""
    return RECORD_AT + (seed & 0xFF) * RECORD_SIZE


def fixed_cases():
    """Six shapes: the caller `FUN_00451330` uses over an empty and over a joined
    head, words whose high halves differ from the low half, all zero words, the
    word boundary and a first word whose low half is zero."""
    prev = emu.HEAP + 0x600000
    dll = emu.HEAP + 0x610000
    return [(0xFFF, dll, 0, 0, 21),
            (0xFFF, dll, 0, prev, 22),
            (0x12345678, 0x9ABCDEF0, 0x11112222, prev, 23),
            (0, 0, 0, 0, 24),
            (0xFFFF, 0xFFFFFFFF, 0, prev, 25),
            (0x10000, 0, prev, 0, 26)]


def random_case(rng):
    """Three stack words and the head the block joins."""
    return (rng.getrandbits(32), rng.getrandbits(32), rng.getrandbits(32),
            rng.choice((0, emu.HEAP + 0x600000, rng.getrandbits(31))),
            rng.getrandbits(24))


def model(case, mutation=None):
    """What the entry should leave: the four calls, the block, the head, the
    registers, ESP, the two stack windows and the guard."""
    (first, second, third, head, seed) = case
    incoming = incoming_of(seed)
    block_at = record_at_of(seed)
    registers = dict(incoming)

    calls = []
    if mutation != "pre_call_missing":
        calls.append(("pre", (incoming["ebp"], emu.RET_MAGIC, first, second,
                              third)))
    if mutation != "heap_call_skipped":
        calls.append(("heap", (0 if mutation == "alloc_flags_are_zero"
                               else FLAGS,
                               8 if mutation == "alloc_size_is_eight" else
                               (16 if mutation == "alloc_size_is_sixteen"
                                else SIZE))))
    seen = (incoming["ebp"], emu.RET_MAGIC, first, second)
    if mutation == "post_call_earlier":
        calls.append(("post", seen))
        calls.append(("alloc", (0 if mutation == "heap_handle_is_zero"
                                else HEAP_HANDLE, FLAGS, SIZE)))
    else:
        calls.append(("alloc", (0 if mutation == "heap_handle_is_zero"
                                else HEAP_HANDLE, FLAGS, SIZE)))
        if mutation != "post_call_missing":
            calls.append(("post", seen))

    block = bytearray(pattern(RECORD_SIZE, seed))
    low = first & WORD_MASK
    if mutation == "word_is_the_full_arg":
        block[0:4] = dword(first)
    elif mutation == "word_is_the_count":
        block[0:2] = struct.pack("<H", 1)
    elif mutation != "record_not_written":
        block[0:2] = struct.pack("<H", low)
    if mutation == "payload_is_the_first_word":
        block[4:8] = dword(low)
    elif mutation != "record_not_written":
        block[4:8] = dword(second)
    if mutation == "next_is_zero":
        block[8:12] = dword(0)
    elif mutation == "next_is_the_record":
        block[8:12] = dword(block_at)
    elif mutation != "record_not_written":
        block[8:12] = dword(head)

    if mutation == "head_not_updated":
        found_head = head
    elif mutation == "head_is_the_old_record":
        found_head = block_at + RECORD_SIZE
    else:
        found_head = block_at
    if mutation == "head_written":
        found_head = 0

    registers["eax"] = 0x12345678 if mutation == "eax_clobbered" else 1
    registers["ebx"] = 0 if mutation == "ebx_clobbered" else incoming["ebx"]
    registers["ecx"] = (0 if mutation == "ecx_clobbered" else
                        (found_head if mutation == "ecx_is_the_new_head"
                         else head))
    registers["edx"] = (0 if mutation == "edx_clobbered" else
                        (low if mutation == "edx_is_the_first_word"
                         else second))
    registers["esi"] = 0 if mutation == "esi_clobbered" else incoming["esi"]
    registers["edi"] = 0 if mutation == "edi_clobbered" else incoming["edi"]
    registers["ebp"] = incoming["ebp"]

    below = bytearray(pattern(STACK_WINDOW, seed))
    if mutation != "saved_ebp_missing":
        below[SAVED_EBP:SAVED_EBP + 4] = dword(incoming["ebp"])
    if mutation != "post_return_missing":
        below[POST_RETURN_WORD:POST_RETURN_WORD + 4] = dword(POST_RETURN)
    if mutation != "flags_word_missing":
        below[FLAGS_WORD:FLAGS_WORD + 4] = dword(FLAGS)
    if mutation != "heap_word_missing":
        below[HANDLE_WORD:HANDLE_WORD + 4] = dword(HEAP_HANDLE)
    if mutation == "alloc_return_wrong":
        below[ALLOC_RETURN_WORD:ALLOC_RETURN_WORD + 4] = dword(POST_RETURN)
    else:
        below[ALLOC_RETURN_WORD:ALLOC_RETURN_WORD + 4] = dword(ALLOC_RETURN)
    if mutation == "below_written":
        below[0:4] = dword(0)

    above = bytearray(pattern(STACK_WINDOW, seed))
    above[0:4] = dword(emu.RET_MAGIC)
    above[FIRST_WORD:FIRST_WORD + 4] = dword(first)
    above[SECOND_WORD:SECOND_WORD + 4] = dword(second)
    above[THIRD_WORD:THIRD_WORD + 4] = dword(third)
    if mutation == "above_written":
        above[0:4] = dword(0)

    guard = pattern(RECORD_SIZE, seed)
    if mutation == "guard_written":
        guard = b"\x00" * 4 + guard[4:]

    if mutation == "ret_is_not_c":
        esp = ENTRY_ESP + 4
    elif mutation == "esp_off_by_four":
        esp = ESP_AFTER_RET + 4
    else:
        esp = ESP_AFTER_RET
    return {"calls": tuple(calls), "record": bytes(block), "head": found_head,
            "registers": dict((n, registers[n]) for n in REGISTERS),
            "esp": esp, "below": bytes(below), "above": bytes(above),
            "guard": bytes(guard)}


MUTATIONS = ("pre_call_missing", "post_call_missing", "post_call_earlier",
             "heap_call_skipped", "alloc_flags_are_zero", "alloc_size_is_eight",
             "alloc_size_is_sixteen", "heap_handle_is_zero",
             "word_is_the_full_arg", "word_is_the_count",
             "payload_is_the_first_word", "next_is_zero",
             "next_is_the_record", "record_not_written", "head_not_updated",
             "head_is_the_old_record", "head_written", "ecx_is_the_new_head",
             "edx_is_the_first_word", "eax_clobbered", "ebx_clobbered",
             "ecx_clobbered", "edx_clobbered", "esi_clobbered",
             "edi_clobbered", "saved_ebp_missing", "post_return_missing",
             "alloc_return_wrong", "flags_word_missing", "heap_word_missing",
             "ret_is_not_c",
             "esp_off_by_four", "below_written", "above_written",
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
    """One emulator running the entry with the two calls, the two imports and
    the head the case seeds."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        if bytes(machine.read(FUNC, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} does not carry the {len(STOCK)} body "
                             f"bytes the oracle rebuilds")
        self.calls = []
        self.block_at = RECORD_AT
        machine.hook(PRE_CALL, self.on_pre, 0)
        machine.hook(POST_CALL, self.on_post, 0)
        machine.slots[machine.r32(HEAP_IAT)] = ("GetProcessHeap", self.on_heap)
        machine.slots[machine.r32(ALLOC_IAT)] = ("HeapAlloc", self.on_alloc)

    def on_pre(self, current):
        """FUN_0041c1a0: the call before the allocation."""
        self.calls.append(("pre", tuple(current.arg(index)
                                        for index in range(5))))
        return 0x77770000

    def on_heap(self, current):
        """GetProcessHeap: the two words already sitting on the stack."""
        self.calls.append(("heap", (current.arg(0), current.arg(1))))
        return (HEAP_HANDLE, 0)

    def on_alloc(self, current):
        """HeapAlloc: the handle, the flags and the size it was handed."""
        self.calls.append(("alloc", tuple(current.arg(index)
                                          for index in range(3))))
        return (self.block_at, 3)        # stdcall: the callee drops its three words

    def on_post(self, current):
        """FUN_0041c1e0: reached with ESP back at the entry word, so the three
        HeapAlloc words are gone and the four incoming words are still there."""
        self.calls.append(("post", tuple(current.arg(index)
                                         for index in range(4))))
        self.post_head = struct.unpack("<I", bytes(current.read(HEAD, 4)))[0]
        self.post_record = bytes(current.read(self.block_at, RECORD_SIZE))
        return 0x88880000

    def run(self, case):
        """(the three stack words, the head, the seed)."""
        machine = self.machine
        mu = machine.mu
        (first, second, third, head, seed) = case
        incoming = incoming_of(seed)
        self.calls = []
        self.post_head = None
        self.post_record = None
        self.block_at = record_at_of(seed)
        mu.mem_write(self.block_at, pattern(RECORD_SIZE, seed))
        mu.mem_write(GUARD, pattern(RECORD_SIZE, seed))
        mu.mem_write(HEAD, dword(head))
        mu.mem_write(ENTRY_ESP - STACK_WINDOW, pattern(STACK_WINDOW, seed))
        mu.mem_write(ENTRY_ESP, pattern(STACK_WINDOW, seed))
        machine.call(FUNC, first, second, third, limit=CALL_LIMIT,
                     regs=dict((name, incoming[name]) for name in REGISTERS))
        found = {"calls": tuple(self.calls),
                 "post_head": self.post_head,
                 "post_record": self.post_record,
                 "record": bytes(mu.mem_read(self.block_at, RECORD_SIZE)),
                 "head": struct.unpack("<I", bytes(mu.mem_read(HEAD, 4)))[0],
                 "esp": mu.reg_read(UC_X86_REG_ESP),
                 "below": bytes(mu.mem_read(ENTRY_ESP - STACK_WINDOW,
                                            STACK_WINDOW)),
                 "above": bytes(mu.mem_read(ENTRY_ESP, STACK_WINDOW)),
                 "guard": bytes(mu.mem_read(GUARD, RECORD_SIZE))}
        found["registers"] = dict(
            (name, mu.reg_read(getattr(x86_const, "UC_X86_REG_" + name.upper())))
            for name in REGISTERS)
        return found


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
                        f"second=0x{case[1]:08x} head=0x{case[3]:08x} "
                        f"{key}: {describe(key, got[key], want[key])}")
        if got["post_head"] != want["head"] or got["post_record"] != want["record"]:
            return (f"case {number} FUN_{FUNC:08x} first=0x{case[0]:08x} "
                    f"the node is not published at the post call: head "
                    f"0x{got['post_head']:#x} (want 0x{want['head']:#x}), record "
                    f"{got['post_record'][:12].hex()} (want {want['record'][:12].hex()})")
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
    main()