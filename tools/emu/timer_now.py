# SPDX-License-Identifier: GPL-3.0-or-later
"""The 0x564340 timer sample of game.exe 1.14d, against a model transcribed
from its disassembly.

Run: cd tools/emu && .venv/bin/python timer_now.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00564340

`FUN_00564340` (80 bytes, 0x564340..0x56438f) takes no stack word and answers
the current timer value in `EAX`. A word at `DAT_0088c7a0` picks the source:
when it is not 0 the entry samples `QueryPerformanceCounter`, scales the count
by 0x3e8 and divides by a 64-bit word pair; when it is 0 the entry calls
`GetTickCount` and hands that back.

    00564340  PUSH EBP
    00564341  MOV EBP,ESP
    00564343  SUB ESP,0x8                       ; the count, [EBP-0x8] and [EBP-0x4]
    00564346  CMP dword ptr [0x0088c7a0],0x0
    0056434d  JZ 0x00564386
    0056434f  LEA EAX,[EBP - 0x8]
    00564352  PUSH EAX
    00564353  CALL dword ptr [0x006cc25c]       ; QueryPerformanceCounter(&count)
    00564359  MOV ECX,dword ptr [EBP - 0x4]     ; the count high
    0056435c  MOV EDX,dword ptr [EBP - 0x8]     ; the count low
    0056435f  PUSH 0x0
    00564361  PUSH 0x3e8
    00564366  PUSH ECX
    00564367  PUSH EDX
    00564368  CALL 0x00684c60                   ; the 64x32 product, EDX:EAX
    0056436d  MOV ECX,dword ptr [0x0088c794]    ; the divisor high
    00564373  PUSH ECX
    00564374  MOV ECX,dword ptr [0x0088c790]    ; the divisor low
    0056437a  PUSH ECX
    0056437b  PUSH EDX
    0056437c  PUSH EAX
    0056437d  CALL 0x00684240                   ; the 64-bit divide, EDX:EAX
    00564382  MOV ESP,EBP
    00564384  POP EBP
    00564385  RET

    00564386  CALL dword ptr [0x006cc260]       ; GetTickCount(), no word
    0056438c  MOV ESP,EBP
    0056438e  POP EBP
    0056438f  RET

`pefile` on `../../../deps/bin/game.exe` on 2026-12-10 reads the two import
slots: `0x6cc25c` is `KERNEL32.dll QueryPerformanceCounter` and `0x6cc260` is
`KERNEL32.dll GetTickCount`. `FUN_00684c60` returns through `ret 0x10` on four
words, the two halves of the multiplicand over the two halves of the multiplier,
and `FUN_00684240` takes four words too, the dividend over the divisor, and
keeps its signs in `EDI`; both are the CRT's 64-bit arithmetic helpers, so the
oracle replaces each with a stand-in that answers what the case names and
records the words it is entered with. The epilogue is `MOV ESP,EBP`, so the
frame the calls left is dropped and the only stack word the entry cleans is its
own return address. `MOV dword ptr [EBX],EAX` at `0x564a11` stores the answer
as the first word of a record and `0x564b83` subtracts it from a stored word to
decide whether `FUN_005642e0` runs, so both callers read it as a time. The two
globals sit inside the record `0x88c788..0x88caa8` that `game_slot_init`
(`FUN_00564a00`) fills; the oracle reads them and writes nothing back.
`XrefsTo 0x564340` on 2026-12-10 lists `FUN_00564a00` at `0x564a0c` and
`FUN_00564b20` at `0x564b7c`. `--mutation-check` plants one defect at a time in
the model and requires each of them to be caught. Checks game.exe only.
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

FUNC = 0x564340
NAME = "timer_now"
MULTIPLY = 0x684C60                          # the 64x32 product helper
DIVIDE = 0x684240                            # the 64-bit divide helper
QPC_RET = 0x564359                           # the word after the 6-byte CALL
TICK_RET = 0x56438C                           # the word after the 6-byte CALL
MULT_RET = 0x56436D                          # the word after CALL 0x684c60
DIV_RET = 0x564382                           # the word after CALL 0x684240
G_DIVISOR_LOW = 0x88C790                     # DAT_0088c790
G_DIVISOR_HIGH = 0x88C794                    # DAT_0088c794
G_FLAG = 0x88C7A0                            # DAT_0088c7a0
WINDOW = 0x88C790                            # the record window the entry reads
WINDOW_SIZE = 0x20                           # 0x88c790..0x88c7af
FLAG_OFFSET = G_FLAG - WINDOW                # +0x10
DIVISOR_LOW_OFFSET = 0x00
DIVISOR_HIGH_OFFSET = 0x04
SCALE = 0x3E8                                # PUSH 0x3e8
GUARD = emu.HEAP + 0x40000                   # a buffer the entry must not touch
GUARD_SIZE = 0x20
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
STOCK = bytes.fromhex("558bec"               # PUSH EBP, MOV EBP,ESP
                      "83ec08"               # SUB ESP,0x8
                      "833da0c7880000"       # CMP dword ptr [0x88c7a0],0
                      "7437"                 # JZ 0x564386
                      "8d45f8"               # LEA EAX,[EBP-0x8]
                      "50"                   # PUSH EAX
                      "ff155cc26c00"         # CALL dword ptr [0x6cc25c]
                      "8b4dfc"               # MOV ECX,[EBP-0x4]
                      "8b55f8"               # MOV EDX,[EBP-0x8]
                      "6a00"                 # PUSH 0x0
                      "68e8030000"           # PUSH 0x3e8
                      "51"                   # PUSH ECX
                      "52"                   # PUSH EDX
                      "e8f3081200"           # CALL 0x684c60
                      "8b0d94c78800"         # MOV ECX,[0x88c794]
                      "51"                   # PUSH ECX
                      "8b0d90c78800"         # MOV ECX,[0x88c790]
                      "51"                   # PUSH ECX
                      "52"                   # PUSH EDX
                      "50"                   # PUSH EAX
                      "e8befe1100"           # CALL 0x684240
                      "8be5"                 # MOV ESP,EBP
                      "5d"                   # POP EBP
                      "c3"                   # RET
                      "ff1560c26c00"         # CALL dword ptr [0x6cc260]
                      "8be5"                 # MOV ESP,EBP
                      "5d"                   # POP EBP
                      "c3")                  # RET
assert len(STOCK) == 0x564390 - FUNC, f"STOCK is {len(STOCK)} bytes"
MASK = 0xFFFFFFFF
CALL_LIMIT = 20000
STACK_WINDOW = 0x20
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 4                      # the return word only
ESP_AFTER_RET = ENTRY_ESP + 4                # the bare RET pops the return word
LOCAL_LOW = ENTRY_ESP - 0xc                  # [EBP-0x8], the count low
LOCAL_HIGH = ENTRY_ESP - 0x8                 # [EBP-0x4], the count high
RETURN_WORD = 0x1C                           # ENTRY_ESP - 0x4 inside below
COUNT_LOW = 0x14                             # ENTRY_ESP - 0xc inside below
COUNT_HIGH = 0x18                            # ENTRY_ESP - 0x8 inside below
QUOTIENT_LOW = 0x04                          # ENTRY_ESP - 0x1c inside below
QUOTIENT_HIGH = 0x08
DIVISOR_LOW_SLOT = 0x0C
DIVISOR_HIGH_SLOT = 0x10
LAST_RETURN = 0x00                           # ENTRY_ESP - 0x20 inside below
TICK_RETURN_SLOT = 0x10                      # ENTRY_ESP - 0x10 inside below
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")
ENTRY_REGISTERS = ("eax", "ebx", "esi", "edi", "ebp")   # what regs supplies


def pattern(size, seed):
    """A block with no zero byte in it, so a written 0 shows anywhere."""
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


def samples_taken(case, mutation):
    """Whether the entry takes the counter path."""
    (flag, count, tick, divisor, product, quotient, seed) = case
    taken = flag != 0
    if mutation == "flag_test_is_inverted":
        taken = not taken
    elif mutation == "flag_test_ignores_the_word":
        taken = True
    return taken


def words_of(value):
    """The two halves of a 64-bit word the case supplies."""
    return value & MASK, (value >> 32) & MASK


def local_words(case, mutation):
    """The two words the count locals hold once the counter call ran: the count
    the stand-in stores, or the seeded pattern when it stores nothing."""
    (flag, count, tick, divisor, product, quotient, seed) = case
    if mutation == "counter_call_is_skipped":
        seeded = pattern(STACK_WINDOW, seed)
        return (int.from_bytes(seeded[COUNT_LOW:COUNT_LOW + 4], "little"),
                int.from_bytes(seeded[COUNT_HIGH:COUNT_HIGH + 4], "little"))
    low, high = words_of(count)
    if mutation == "qpc_halves_are_swapped":
        low, high = high, low
    return low, high


def events_of(case, mutation):
    """The calls in order, each with its return word, how far below the entry
    ESP its stub runs and the words it is handed."""
    (flag, count, tick, divisor, product, quotient, seed) = case
    events = []
    if not samples_taken(case, mutation):
        if mutation != "tick_call_is_skipped":
            events.append((TICK_RET, -0x10))
        return tuple(events)
    if mutation != "counter_call_is_skipped":
        events.append((QPC_RET, -0x14, LOCAL_LOW))
    low, high = local_words(case, mutation)
    if mutation == "local_low_is_not_read":
        low = 0
    if mutation == "local_high_is_not_read":
        high = 0
    first, second = SCALE, 0
    if mutation == "multiplier_words_are_swapped":
        first, second = second, first
    if mutation == "scale_is_not_thousand":
        first = 1
    events.append((MULT_RET, -0x20, low, high, first, second))
    product_low, product_high = words_of(product)
    if mutation == "multiply_answer_is_dropped":
        product_low = product_high = 0
    if mutation == "product_words_are_swapped":
        product_low, product_high = product_high, product_low
    divisor_low, divisor_high = words_of(divisor)
    if mutation == "divisor_words_are_swapped":
        divisor_low, divisor_high = divisor_high, divisor_low
    if mutation == "divisor_takes_the_local":
        divisor_low, divisor_high = words_of(count)
    events.append((DIV_RET, -0x20, product_low, product_high,
                   divisor_low, divisor_high))
    return tuple(events)


def registers_of(case, mutation):
    """The seven registers the entry leaves."""
    (flag, count, tick, divisor, product, quotient, seed) = case
    incoming = incoming_of(seed)
    registers = dict(incoming)
    if samples_taken(case, mutation):
        divisor_low, _divisor_high = words_of(divisor)
        eax = quotient & MASK
        edx = (quotient >> 32) & MASK
        if mutation == "dividend_answer_is_dropped":
            eax = 0
        elif mutation == "remainder_is_returned":
            eax = (quotient >> 32) & MASK
        if mutation == "ecx_keeps_the_incoming":
            registers["ecx"] = incoming["ecx"]
        else:
            registers["ecx"] = divisor_low
        if mutation != "edx_keeps_the_incoming":
            registers["edx"] = edx
    else:
        eax = 0 if mutation == "tick_answer_is_dropped" else tick & MASK
    registers["eax"] = eax
    for name in REGISTERS:
        if mutation == f"{name}_clobbered":
            registers[name] = 0
    return registers


def below_of(case, mutation):
    """The 0x20 bytes below the entry ESP: the saved `EBP`, the count the
    counter call stores and the words the two calls leave."""
    (flag, count, tick, divisor, product, quotient, seed) = case
    below = bytearray(pattern(STACK_WINDOW, seed))
    if mutation != "saved_ebp_missing":
        below[RETURN_WORD:RETURN_WORD + 4] = dword(incoming_of(seed)["ebp"])
    if samples_taken(case, mutation):
        product_low, product_high = words_of(product)
        if mutation == "multiply_answer_is_dropped":
            product_low = product_high = 0
        low, high = local_words(case, mutation)
        below[COUNT_LOW:COUNT_LOW + 4] = dword(low)
        below[COUNT_HIGH:COUNT_HIGH + 4] = dword(high)
        below[QUOTIENT_LOW:QUOTIENT_LOW + 4] = dword(product_low)
        below[QUOTIENT_HIGH:QUOTIENT_HIGH + 4] = dword(product_high)
        divisor_low, divisor_high = words_of(divisor)
        if mutation == "divisor_words_are_swapped":
            divisor_low, divisor_high = divisor_high, divisor_low
        if mutation == "divisor_takes_the_local":
            divisor_low, divisor_high = words_of(count)
        below[DIVISOR_LOW_SLOT:DIVISOR_LOW_SLOT + 4] = dword(divisor_low)
        below[DIVISOR_HIGH_SLOT:DIVISOR_HIGH_SLOT + 4] = dword(divisor_high)
        if mutation == "return_word_is_the_multiply_call":
            below[LAST_RETURN:LAST_RETURN + 4] = dword(MULT_RET)
        else:
            below[LAST_RETURN:LAST_RETURN + 4] = dword(DIV_RET)
    else:
        below[TICK_RETURN_SLOT:TICK_RETURN_SLOT + 4] = dword(TICK_RET)
    return bytes(below)


def above_of(case, mutation):
    """The 0x20 bytes at the entry ESP: the return word and nothing else."""
    above = bytearray(pattern(STACK_WINDOW, case[6]))
    if mutation == "return_word_written":
        above[0:4] = dword(0)
    else:
        above[0:4] = dword(emu.RET_MAGIC)
    if mutation == "word_above_written":
        above[4:8] = dword(0)
    return bytes(above)


def window_of(case, mutation):
    """The 0x20 bytes of the record the entry reads."""
    (flag, count, tick, divisor, product, quotient, seed) = case
    divisor_low, divisor_high = words_of(divisor)
    window = bytearray(pattern(WINDOW_SIZE, seed))
    window[DIVISOR_LOW_OFFSET:DIVISOR_LOW_OFFSET + 4] = dword(divisor_low)
    window[DIVISOR_HIGH_OFFSET:DIVISOR_HIGH_OFFSET + 4] = dword(divisor_high)
    window[FLAG_OFFSET:FLAG_OFFSET + 4] = dword(flag)
    if mutation == "record_word_written":
        window[DIVISOR_LOW_OFFSET:DIVISOR_LOW_OFFSET + 4] = dword(0)
    return bytes(window)


def model(case, mutation=None):
    """What the entry should leave: the seven registers, `ESP`, the calls it
    makes, the record window, the guard and the two stack windows."""
    seed = case[6]
    guard = pattern(GUARD_SIZE, seed)
    if mutation == "guard_written":
        guard = b"\x00" * 4 + guard[4:]
    esp = ENTRY_ESP + 8 if mutation == "ret_is_not_bare" else ESP_AFTER_RET
    return {"events": events_of(case, mutation),
            "registers": registers_of(case, mutation), "esp": esp,
            "window": window_of(case, mutation), "guard": bytes(guard),
            "below": below_of(case, mutation), "above": above_of(case, mutation)}


MUTATIONS = ("flag_test_is_inverted", "flag_test_ignores_the_word",
             "tick_answer_is_dropped", "dividend_answer_is_dropped",
             "remainder_is_returned", "scale_is_not_thousand",
             "tick_call_is_skipped", "counter_call_is_skipped",
             "qpc_halves_are_swapped", "local_low_is_not_read",
             "local_high_is_not_read", "multiplier_words_are_swapped",
             "multiply_answer_is_dropped", "product_words_are_swapped",
             "divisor_words_are_swapped", "divisor_takes_the_local",
             "ecx_keeps_the_incoming", "edx_keeps_the_incoming",
             "return_word_is_the_multiply_call", "eax_clobbered",
             "ebx_clobbered", "ecx_clobbered", "edx_clobbered",
             "esi_clobbered", "edi_clobbered", "ebp_clobbered",
             "saved_ebp_missing", "ret_is_not_bare", "word_above_written",
             "return_word_written", "record_word_written", "guard_written")


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if key == "registers":
        for name in want:
            if got[name] != want[name]:
                return (f"{name}: got=0x{got[name]:08x} want=0x{want[name]:08x}")
        return "registers differ but no field does"
    if key == "events":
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
    """One emulator with the two imports and the two helpers replaced by
    stand-ins; each case refills the windows."""

    def __init__(self, exe, mutation=None):
        self.machine = emu.Emu(exe)
        self.mutation = mutation
        self.events = ()
        self.count = 0
        self.tick = 0
        self.product = 0
        self.quotient = 0
        machine = self.machine
        for at, stock, what in ((FUNC, STOCK, "body"),):
            if bytes(machine.read(at, len(stock))) != stock:
                raise SystemExit(f"FUN_{FUNC:08x} does not carry the {len(stock)} "
                                 f"{what} bytes the oracle rebuilds")
        for slot, (name, _) in list(machine.slots.items()):
            if name == "QueryPerformanceCounter":
                machine.slots[slot] = (name, self.on_counter)
            elif name == "GetTickCount":
                machine.slots[slot] = (name, self.on_tick)
        machine.hook(MULTIPLY, self.on_multiply, 4)
        machine.hook(DIVIDE, self.on_divide, 4)

    def on_counter(self, machine):
        """The counter stand-in: the record of how it is entered with, then the
        count this case stores."""
        mu = machine.mu
        esp = mu.reg_read(UC_X86_REG_ESP)
        target = machine.arg(0)
        self.events += ((machine.r32(esp), esp - ENTRY_ESP, target),)
        low, high = words_of(self.count)
        machine.w32(target, low)
        machine.w32(target + 4, high)
        return 0, 1

    def on_tick(self, machine):
        """The tick stand-in: the record of how it is entered with."""
        mu = machine.mu
        esp = mu.reg_read(UC_X86_REG_ESP)
        self.events += ((machine.r32(esp), esp - ENTRY_ESP),)
        return self.tick, 0

    def on_multiply(self, machine):
        """The product stand-in: the record of the four words, then the product
        this case answers."""
        mu = machine.mu
        esp = mu.reg_read(UC_X86_REG_ESP)
        self.events += ((machine.r32(esp), esp - ENTRY_ESP, machine.arg(0),
                         machine.arg(1), machine.arg(2), machine.arg(3)),)
        low, high = words_of(self.product)
        mu.reg_write(UC_X86_REG_EDX, high)
        return low

    def on_divide(self, machine):
        """The divide stand-in: the record of the four words, then the quotient
        this case answers."""
        mu = machine.mu
        esp = mu.reg_read(UC_X86_REG_ESP)
        self.events += ((machine.r32(esp), esp - ENTRY_ESP, machine.arg(0),
                         machine.arg(1), machine.arg(2), machine.arg(3)),)
        low, high = words_of(self.quotient)
        mu.reg_write(UC_X86_REG_EDX, high)
        return low

    def run(self, case):
        """(the record word, the count, the tick, the divisor, the product, the
        quotient, the seed)."""
        machine = self.machine
        mu = machine.mu
        (flag, count, tick, divisor, product, quotient, seed) = case
        incoming = incoming_of(seed)
        self.events = ()
        self.count = count
        self.tick = tick
        self.product = product
        self.quotient = quotient
        mu.mem_write(WINDOW, pattern(WINDOW_SIZE, seed))
        for offset, word in ((DIVISOR_LOW_OFFSET, divisor & MASK),
                             (DIVISOR_HIGH_OFFSET, (divisor >> 32) & MASK),
                             (FLAG_OFFSET, flag)):
            machine.w32(WINDOW + offset, word)
        mu.mem_write(GUARD, pattern(GUARD_SIZE, seed))
        mu.mem_write(ENTRY_ESP - STACK_WINDOW, pattern(STACK_WINDOW, seed))
        mu.mem_write(ENTRY_ESP, pattern(STACK_WINDOW, seed))
        machine.call(FUNC, limit=CALL_LIMIT, ecx=incoming["ecx"],
                     edx=incoming["edx"],
                     regs=dict((name, incoming[name])
                               for name in ENTRY_REGISTERS))
        return {"events": self.events,
                "registers": dict((name, mu.reg_read(REGISTER[name]))
                                  for name in REGISTERS),
                "esp": mu.reg_read(UC_X86_REG_ESP),
                "window": bytes(mu.mem_read(WINDOW, WINDOW_SIZE)),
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
    rig = Rig(str(exe), mutation)
    rng = random.Random(seed)
    cases = list(fixed_cases())
    cases.extend(random_case(rng) for _ in range(max(0, count - len(cases))))
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model(case, mutation)
        for key in want:
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} flag={case[0]} "
                        f"count={case[1]:016x} divisor={case[3]:016x} "
                        f"{key}: {describe(key, got[key], want[key])}")
        eip = rig.machine.mu.reg_read(UC_X86_REG_EIP)
        if eip != emu.RET_MAGIC:
            return (f"case {number} FUN_{FUNC:08x} did not return: "
                    f"eip=0x{eip:08x}")
    return None


def fixed_cases():
    """Five shapes: the counter off, the counter on with a small count, a count
    whose halves differ, a divisor with its high word set and a divisor of 1."""
    return [(0, 0, 0x1234, 0x1000, 0, 0, 31),
            (1, 0x00000001F00D0001, 0xABCD, 0x2E20, 0x1E8480, 0x78, 37),
            (7, 0xDEADBEEFCAFEBABE, 0x0, 0xFFFFFFFF00000001, 0, 0, 41),
            (1, 0xFFFFFFFFFFFFFFFF, 0x55, 1, 0xFFFFFFFFFFFFFF9C,
             0xFFFFFFFFFFFFFFFF, 43),
            (0x100, 0x0000000A, 0x99, 0x00000003, 0x2710, 0xD05, 47)]


def random_case(rng):
    """The record word, the count, the tick, the divisor, the two helper
    answers and the seed."""
    flag = rng.choice((0, 0, 1, 2, 0x80, MASK))
    count = rng.getrandbits(64)
    tick = rng.getrandbits(32)
    divisor = rng.choice((0, 1, 2, 3, 0x3e8, 0x10000, 0xFFFFFFFF,
                          rng.getrandbits(64)))
    return (flag, count, tick, divisor, rng.getrandbits(64),
            rng.getrandbits(64), rng.getrandbits(24))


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