# SPDX-License-Identifier: GPL-3.0-or-later
"""The float pow10 clamp of game.exe 1.14d, against a model from its disassembly.

Run: cd tools/emu && .venv/bin/python float_pow10_clamp.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00516670

`FUN_00516670` (93 bytes, 0x516670..0x5166cc) takes one 32-bit float on the stack
and answers in ST0 with 1.0, with 0.0, or with `crt_pow`'s answer, over five
double constants of the image (the values below are the bytes at those addresses
in the local game.exe, read 2026-12-08):

    00516670  PUSH EBP                        ; 55
    00516671  MOV EBP,ESP                     ; 8b ec
    00516673  FLD float ptr [EBP + 0x8]       ; d9 45 08      x, the argument
    00516676  FLD ST0                         ; d9 c0         x, x
    00516678  FLD qword ptr [0x006deb28]      ; dd 05 ..      ADD = 1e-4
    0051667e  FADD ST1, ST0                   ; dc c1         ST1 = x + ADD
    00516680  FXCH                            ; d9 c9         ST0 = x + ADD
    00516682  FCOMP qword ptr [0x006cef20]    ; dc 1d ..      ZERO = 0.0, pop
    00516688  FNSTSW AX                       ; df e0
    0051668a  TEST AH, 0x41                   ; f6 c4 41
    0051668d  JNZ 0x00516699                  ; 75 0a
    0051668f  FSTP ST1                        ; dd d9         drop x
    00516691  FSTP ST0                        ; dd d8
    00516693  FLD1                            ; d9 e8         1.0
    00516695  POP EBP                         ; 5d
    00516696  RET 0x4                         ; c2 04 00

    00516699  FSUBR ST0, ST1                  ; d8 e9         ST0 = x - ADD
    0051669b  FCOMP qword ptr [0x006deb38]    ; dc 1d ..      LOW = -10000.0, pop
    005166a1  FNSTSW AX                       ; df e0         ST0 is x again
    005166a3  TEST AH, 0x5                    ; f6 c4 05
    005166a6  JP 0x005166b0                   ; 7a 08
    005166a8  FSTP ST0                        ; dd d8         drop x
    005166aa  FLDZ                            ; d9 ee         0.0
    005166ac  POP EBP / RET 0x4               ; 5d c2 04 00

    005166b0  FDIV qword ptr [0x006deb30]     ; dc 35 ..      DIV = 2000.0
    005166b6  FLD qword ptr [0x006cd040]      ; dd 05 ..      TEN = 10.0
    005166bc  FXCH                            ; d9 c9         ST0 = x / DIV
    005166be  CALL 0x00687c10                 ; crt_pow: TEN ** (x / DIV)
    005166c3  FSTP float ptr [EBP + 0x8]      ; d9 5d 08      the answer over x
    005166c6  FLD float ptr [EBP + 0x8]       ; d9 45 08
    005166c9  POP EBP / RET 0x4               ; 5d c2 04 00

Both `FCOMP`s pop the register stack and leave the value below them, so the first
one leaves `ADD` and `x` and the second leaves `x`: the value the `FDIV` divides
is the argument `x` and not `x - ADD`, which only feeds the second comparison.
The `FSTP float ptr [EBP + 0x8]` of the third arm rounds the answer to 32 bits
and the closing `FLD` pushes it back, so the argument word ends up holding the
answer there and keeps the argument in the other two arms.

The callee's own body is not run: the oracle hooks `crt_pow` (names.tsv
00687c10), which answers a fresh value per case carried in the case. A hook reads
the call site (the return word at `[ESP]`) and the argument word (`[ESP + 12]`)
from the emulated stack, saves the return word in a cell and points the stub at a
heap snippet; that snippet pushes the saved word back where the `CALL` left it,
pops the two register-stack entries into 8-byte cells and pushes the case's
answer, then jumps to the address this function's `CALL` returns to. It writes no
register, so the seven the case reads after the return are the seven the function
had.

The observables of a case: the hook event (the callee, the return address, the
`ESP` at the call, the argument word and the seven registers), the two status
words the `FNSTSW AX` instructions leave (read at 0x51668a and 0x5166a3, a
sentinel while an arm does not reach them), the argument word after the call, the
0x40 bytes below and at the entry `ESP`, the seven registers, `ESP`,
`EIP == emu.RET_MAGIC`, the cells the snippet popped the operands into, the
answer cell, the snippet block, a heap buffer, and the x87 state after the call
(`FNSTSW AX` gives the status word, `FSTP dword [EBP]` reads ST0 into a cell and
pops that entry, so the next case starts where this one was entered). The status
word carries the register stack top at bits 13..11 as tools/emu/float_log_pow.py
relies on, and an `FCOMP` leaves no bit for "greater", 0x0100 for "less", 0x4000
for "equal" and 0x4500 for "unordered"; the model derives those bits from the two
comparisons it computes from the argument, and the run has to agree.

The arm the model picks from the argument `x`: `x + ADD > 0.0` answers 1.0,
otherwise `x - ADD < LOW` answers 0.0 and the rest answers `crt_pow`. A NaN
argument is unordered in both comparisons and takes the `crt_pow` arm, `-inf`
takes the 0.0 arm and `-ADD` takes the `crt_pow` arm through the equal case of
the first comparison. The fixed cases walk the boundary patterns of the 32-bit
float domain (+-0, the smallest subnormal, the smallest normal, 1.0 and -1.0,
2.0, the largest finite, the infinities, a quiet NaN, a signalling NaN, the word
edges) plus the words that sit on the two edges (`ADD`, `-ADD`, `-10000.0`,
`-9999.0` and `-2000.0`), and the random cases draw any dword and take a boundary
pattern now and then.

`d2d` has no counterpart of this function (not compared).
"""
import argparse
import hashlib
import math
import os
import random
import struct
from pathlib import Path

from unicorn import UC_HOOK_CODE, x86_const
from unicorn.x86_const import (UC_X86_REG_AX, UC_X86_REG_EAX, UC_X86_REG_EBX,
                               UC_X86_REG_EBP, UC_X86_REG_ECX, UC_X86_REG_EDX,
                               UC_X86_REG_EDI, UC_X86_REG_ESI, UC_X86_REG_ESP,
                               UC_X86_REG_EIP)

import emu

FUNC = 0x516670
NAME = "float_pow10_clamp"
POW = 0x687C10                      # crt_pow: names.tsv 00687c10
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
STOCK = bytes.fromhex("558becd94508d9c0dd0528eb6d00dcc1"
                      "d9c9dc1d20ef6c00dfe0f6c441750add"
                      "d9ddd8d9e85dc20400d8e9dc1d38eb6d"
                      "00dfe0f6c4057a08ddd8d9ee5dc20400"
                      "dc3530eb6d00dd0540d06c00d9c9e84d"
                      "151700d95d08d945085dc20400")
# the five doubles the function reads, by the address their instruction names
DATA = ((0x6DEB28, 9.999999747378752e-05),      # ADD: the FLD of 0x516678
        (0x6CEF20, 0.0),                        # ZERO: the FCOMP of 0x516682
        (0x6DEB38, -10000.0),                   # LOW: the FCOMP of 0x51669b
        (0x6DEB30, 2000.0),                     # DIV: the FDIV of 0x5166b0
        (0x6CD040, 10.0))                       # TEN: the FLD of 0x5166b6
ADD, ZERO, LOW, DIV, TEN = (value for _, value in DATA)
MARKS = {0x51668A: 1, 0x5166A3: 2}              # the instruction after each FNSTSW AX
SITE = FUNC + 0x53                              # the word the CALL of 0x5166be pushes
PUSH_WORD = bytes.fromhex("ff35")               # PUSH dword [disp32]: the saved site
POP_ESP = bytes.fromhex("83c404")               # ADD ESP, 4: back over that push
JMP_REL = bytes.fromhex("e9")                   # JMP rel32: on to the address it returns to
FSTP_CELL = bytes.fromhex("dd1d")               # FSTP qword [disp32]: pops an operand
FLD_CELL = bytes.fromhex("d905")                # FLD dword [disp32]: pushes the answer
FSTP_DWORD = bytes.fromhex("d95d00c3")          # FSTP dword [EBP]; RET: reads ST0 into a cell
FNSTSW = bytes.fromhex("dfe0c3")                # FNSTSW AX; RET: reads the status word
MASK = 0xFFFFFFFF
WINDOW = 0x40
SCRATCH = 0x80
CELL_SIZE = 32
BLOCK_SIZE = 64
CELL_SEED = 0xDEADBEEF
AX_SEED = 0x5A5A5A5A
CALL_LIMIT = 200000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
PROBE_ESP = SP_INIT - 4
ENTRY_ESP = SP_INIT - 8                         # the return word plus the one argument
TOP_FIRST = 6                                   # three FLDs, then two FCOMP pops
TOP_LAST = 7
TOP_AT_RETURN = 7
STATUS_AT_RETURN = TOP_AT_RETURN << 11
GREATER, LESS, EQUAL, UNORDERED = range(4)
# the bits an FCOMP leaves in the status word, on top of the TOP field
FLAGS = {GREATER: 0x0000, LESS: 0x0100, EQUAL: 0x4000, UNORDERED: 0x4500}
POP_SEED = CELL_SEED | ((CELL_SEED ^ 0x5A5A5A5A) << 32)
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")
# +-0, the smallest subnormal, the smallest normal, 1.0 and -1.0, 2.0, the
# largest finite, the infinities, a quiet NaN, a signalling NaN, the word edges,
# and the words on the two edges of the reading: ADD, -ADD, -10000.0, -9999.0
# and -2000.0
PATTERNS = (0x00000000, 0x80000000, 0x00000001, 0x00800000, 0x3F800000,
            0xBF800000, 0x40000000, 0x7F7FFFFF, 0x7F800000, 0xFF800000,
            0x7FC00000, 0x7FA00000, 0x80000001, 0x7FFFFFFF, 0xFFFFFFFF,
            0x38D1B717, 0xB8D1B717, 0xC61C4000, 0xC61C3C00, 0xC4FA0000)


def pattern(size, seed):
    """A block with no zero byte in it, so a stored 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return struct.pack("<I", value & MASK)


def float_of(word):
    """The double the FLD float ptr of 0x516673 loads from a 32-bit float word."""
    return struct.unpack("<f", dword(word))[0]


def packed(value):
    """An operand as the 8 bytes an FSTP qword leaves in its cell."""
    return struct.unpack("<Q", struct.pack("<d", value))[0]


def compare(left, right):
    """The comparison an FCOMP reports: a NaN is unordered in both directions."""
    if math.isnan(left) or math.isnan(right):
        return UNORDERED
    if left > right:
        return GREATER
    if left < right:
        return LESS
    return EQUAL


def status_of(top, outcome):
    return (top << 11) | FLAGS[outcome]


def snippet_of(cells, saved, answer, block):
    """The bytes of the block a hook jumps to: it puts the word the CALL pushed
    back where the CALL left it, pops the two register-stack entries into cells
    and pushes the cell's answer. It writes no register."""
    code = PUSH_WORD + dword(saved)
    code += b"".join(FSTP_CELL + dword(cell) for cell in cells)
    code += FLD_CELL + dword(answer) + POP_ESP
    return code + JMP_REL + dword(SITE - (block + len(code) + 5))


class Rig:
    """One emulator with crt_pow hooked; each case re-rolls the answer, the
    argument, the frame and the sentinels."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        if bytes(machine.read(FUNC, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} is not the {len(STOCK)} bytes the oracle rebuilds")
        for address, value in DATA:
            if bytes(machine.read(address, 8)) != struct.pack("<d", value):
                raise SystemExit(f"0x{address:08x} is not the double {value!r} the model uses")
        self.entry_esp = ENTRY_ESP
        self.pops = [machine.alloc(64), machine.alloc(64)]
        self.answer = machine.alloc(CELL_SIZE)
        self.saved = machine.alloc(CELL_SIZE)
        self.block = machine.alloc(BLOCK_SIZE)
        self.code = snippet_of(self.pops, self.saved, self.answer, self.block)
        self.code += b"\x00" * (BLOCK_SIZE - len(self.code))
        machine.mu.mem_write(self.block, self.code)
        machine.hook(POW, lambda emu_obj: self.on_call(emu_obj), 0)
        self.scratch = machine.alloc(SCRATCH)
        self.st_cell = machine.alloc(CELL_SIZE)
        self.fstp_snip = machine.alloc(BLOCK_SIZE)
        self.fnstsw_snip = machine.alloc(BLOCK_SIZE)
        machine.mu.mem_write(self.fstp_snip, FSTP_DWORD)
        machine.mu.mem_write(self.fnstsw_snip, FNSTSW)
        self.events = ()
        self.status_words = {}
        machine.mu.hook_add(UC_HOOK_CODE, self.on_mark, begin=FUNC, end=FUNC + len(STOCK) - 1)

    def on_mark(self, mu, address, size, _):
        """The instruction after an FNSTSW AX: the status word that one left.
        A code hook hands over the emulator itself, not the emu wrapper."""
        if address in MARKS:
            self.status_words[MARKS[address]] = mu.reg_read(UC_X86_REG_AX)

    def on_call(self, machine):
        """The hooked callee: record the call site, the argument word and the
        registers, then run into the snippet that pops the operands."""
        mu = machine.mu
        esp = mu.reg_read(UC_X86_REG_ESP)
        site = machine.r32(esp)
        self.events += ((POW, site, esp - self.entry_esp, machine.r32(esp + 12),
                         mu.reg_read(UC_X86_REG_ECX), mu.reg_read(UC_X86_REG_EDX),
                         mu.reg_read(UC_X86_REG_EAX), mu.reg_read(UC_X86_REG_EBX),
                         mu.reg_read(UC_X86_REG_ESI), mu.reg_read(UC_X86_REG_EDI),
                         mu.reg_read(UC_X86_REG_EBP)),)
        machine.w32(self.saved, site)
        machine.w32(esp, self.block)
        return mu.reg_read(UC_X86_REG_EAX)       # the hook leaves the registers alone

    def probe(self, snippet, ebp=0):
        """Run a snippet from the heap: it ends on a RET to emu.RET_MAGIC at
        PROBE_ESP, so the x87 state the call left can be read."""
        machine = self.machine
        machine.w32(PROBE_ESP, emu.RET_MAGIC)
        machine.mu.reg_write(UC_X86_REG_ESP, PROBE_ESP)
        machine.mu.reg_write(UC_X86_REG_EBP, ebp)
        machine.mu.emu_start(snippet, emu.RET_MAGIC, count=CALL_LIMIT)

    def read_status(self):
        """FNSTSW AX: the status word of the register stack the call left."""
        self.probe(self.fnstsw_snip)
        return self.machine.mu.reg_read(UC_X86_REG_AX)

    def read_st0(self):
        """FSTP dword [EBP] with EBP the cell: the cell takes ST0 and the entry is
        popped, so the reads leave the register stack where the call found it."""
        self.machine.w32(self.st_cell, CELL_SEED)
        self.probe(self.fstp_snip, self.st_cell)
        return self.machine.r32(self.st_cell)

    def run(self, case):
        """(word, answer, incoming, seed): set the state, call the function with
        its argument word, and return what it did and left behind."""
        (word, answer, incoming, seed) = case
        machine = self.machine
        mu = machine.mu
        self.events = ()
        self.status_words = {}
        machine.mu.mem_write(self.entry_esp - WINDOW, pattern(WINDOW, seed))
        machine.mu.mem_write(self.entry_esp, pattern(WINDOW, (seed + 1) & 0x7F))
        machine.mu.mem_write(self.entry_esp - 4, dword(incoming["ebp"]))
        machine.mu.mem_write(self.scratch, pattern(SCRATCH, (seed + 2) & 0x7F))
        machine.mu.mem_write(self.answer, dword(answer))
        for cell in self.pops:
            machine.mu.mem_write(cell, struct.pack("<II", CELL_SEED, CELL_SEED ^ 0x5A5A5A5A))
        machine.call(FUNC, word, limit=CALL_LIMIT,
                     regs=dict((name, incoming[name]) for name in REGISTERS))
        result = {
            "events": self.events,
            "ax1": self.status_words.get(1, AX_SEED),
            "ax2": self.status_words.get(2, AX_SEED),
            "slots": (machine.r32(self.entry_esp + 4),),
            "below": bytes(machine.read(self.entry_esp - WINDOW, WINDOW)),
            "above": bytes(machine.read(self.entry_esp, WINDOW)),
            "scratch": bytes(machine.read(self.scratch, SCRATCH)),
            "cells": (machine.r32(self.answer),),
            "snips": bytes(machine.read(self.block, BLOCK_SIZE)),
            "pops": tuple(struct.unpack("<Q", machine.read(cell, 8))[0] for cell in self.pops),
            "esp": mu.reg_read(UC_X86_REG_ESP),
            "eip": mu.reg_read(UC_X86_REG_EIP),
        }
        result.update(dict((name, mu.reg_read(getattr(x86_const, "UC_X86_REG_" + name.upper())))
                           for name in REGISTERS))
        result["status"] = self.read_status()
        result["st0"] = self.read_st0()
        return result


def incoming_of(index, answer):
    """The registers the case hands the function: an EAX that differs from the
    answer, a nonzero EBP for the saved word, one distinct value per register."""
    return {"eax": (answer ^ 0x5A5A5A5A) & MASK, "ebx": 0x0C000000 + index,
            "ecx": 0x20000000 + index, "edx": 0x60000000 + index,
            "esi": 0x40000000 + index, "edi": 0x10000000 + index,
            "ebp": (0x7FFE0000 + index) & MASK}


def fixed_cases():
    """Twenty arguments from the boundary patterns, each with its own answer,
    its own seed and registers that keep EBP nonzero."""
    return [(PATTERNS[index], (0x3F000000 + 0x10101 * index) & MASK,
             incoming_of(index, (0x3F000000 + 0x10101 * index) & MASK), index + 5)
            for index in range(len(PATTERNS))]


def random_case(rng):
    """A random argument word and answer, a boundary pattern now and then, and
    registers that keep EBP nonzero."""
    word = rng.choice(PATTERNS) if rng.randrange(4) == 0 else rng.getrandbits(32)
    answer = rng.getrandbits(32)
    incoming = dict((name, rng.getrandbits(32)) for name in REGISTERS)
    incoming["eax"] = (answer ^ rng.getrandbits(32)) & MASK
    incoming["ebp"] = (incoming["ebp"] | 1) & MASK        # the saved word stays nonzero
    return (word, answer, incoming, rng.getrandbits(8))


def above_image(seed, slots, extras=()):
    """The region at and above the entry ESP as the call should leave it: the
    pattern, the return word, the argument word and any extra write."""
    data = bytearray(pattern(WINDOW, (seed + 1) & 0x7F))
    data[0:4] = dword(emu.RET_MAGIC)
    for offset, value in [(4 + 4 * index, value) for index, value in enumerate(slots)]:
        data[offset:offset + 4] = dword(value)
    for offset, value in extras:
        data[offset:offset + 4] = dword(value)
    return bytes(data)


def arms_of(word, mutation=None):
    """The arm the two comparisons of the disassembly pick and the two
    comparisons themselves, from the argument word alone."""
    x = float_of(word)
    first = compare(x + ADD, ZERO)
    second = compare(x - ADD, LOW)
    if mutation == "arm_a_is_b":
        first = LESS if first == GREATER else first
    if first == GREATER:
        return "a", first, second
    # the second TEST reads the "less" bit alone, so JP takes the pow arm for
    # "greater", for "equal" and for "unordered" alike
    less = second == LESS
    if mutation == "arm_c_needs_greater":
        less = second != GREATER
    return ("b" if less else "c"), first, second


def model(case, code, mutation=None):
    """What the function should do, from the disassembly and the case inputs
    only: the answer is an input of the model, never a value read back from the
    hook. ``code`` is the snippet the rig wrote in its block."""
    (word, answer, incoming, seed) = case
    x = float_of(word)
    arm, first, second = arms_of(word, mutation)
    # FNSTSW AX writes the low half of EAX, so the argument's EAX comes back with
    # the status word of the last comparison in it
    first_status = status_of(TOP_FIRST, first)
    last_status = first_status if arm == "a" else status_of(TOP_LAST, second)
    if arm == "a":
        used, slots, site = 0x3F800000, (word,), None
    elif arm == "b":
        used, slots, site = 0x00000000, (word,), None
    else:
        used, slots, site = answer, (answer,), SITE
    if mutation == "arm_a_is_zero" and arm == "a":
        used = 0x00000000
    elif mutation == "arm_b_is_one" and arm == "b":
        used = 0x00000001
    elif mutation == "st0_is_argument" and arm == "c":
        used = word
    elif mutation == "answer_is_zero" and arm == "c":
        used = 0
    if arm == "c":
        events = ((POW, SITE, -8, word, incoming["ecx"], incoming["edx"],
                   (incoming["eax"] & 0xFFFF0000) | (last_status & 0xFFFF),
                   incoming["ebx"], incoming["esi"], incoming["edi"], ENTRY_ESP - 4),)
    else:
        events = ()
    head, rest = (events[0][:3], events[0][3:]) if events else ((), ())
    if mutation == "event_not_recorded":
        events = ()
    elif events and mutation == "event_site_off_by_one":
        events = (head[:1] + (SITE + 1,) + rest,)
    elif events and mutation == "event_esp_delta_zero":
        events = (head[:2] + (0,) + rest,)
    elif events and mutation == "event_argument_is_zero":
        events = (head + (0,) + rest[1:],)
    elif events and mutation == "event_ebp_is_incoming":
        events = (events[0][:-1] + (incoming["ebp"],),)
    elif events and mutation == "event_eax_is_answer":
        events = (events[0][:6] + (used,) + events[0][7:],)
    if mutation == "ax1_is_the_second":
        first, second = second, first
    ax1 = AX_SEED if mutation == "ax1_not_recorded" else status_of(TOP_FIRST, first)
    ax2 = status_of((TOP_LAST - 1) & 7, second) if mutation == "ax2_top_off_by_one" \
        else status_of(TOP_LAST, second)
    if arm == "a":
        ax2 = AX_SEED
    if mutation == "ax2_when_arm_a":
        ax2 = status_of(TOP_LAST, second)
    if mutation == "slot_keeps_argument" and arm == "c":
        slots = (word,)
    elif mutation == "slot_is_zero" and arm == "c":
        slots = (0,)
    elif mutation == "slot_written_in_arm_a" and arm == "a":
        slots = (answer,)
    extras = [(8, used)] if mutation == "above_caller_written" else []

    below = bytearray(pattern(WINDOW, seed))
    if site is not None:
        below[WINDOW - 8:WINDOW - 4] = dword(site)          # the word the CALL pushed
    below[WINDOW - 4:WINDOW] = dword(incoming["ebp"])       # PUSH EBP
    if mutation == "saved_ebp_missing":
        below[WINDOW - 4:WINDOW] = pattern(WINDOW, seed)[WINDOW - 4:WINDOW]
    elif mutation == "below_written":
        below[WINDOW - 4:WINDOW] = dword(answer)
    elif mutation == "site_written_in_arm_a" and site is None:
        below[WINDOW - 8:WINDOW - 4] = dword(SITE)
    scratch = pattern(SCRATCH, (seed + 2) & 0x7F)
    if mutation == "heap_written":
        scratch = scratch[:8] + b"\x00" + scratch[9:]
    cells = (0,) if mutation == "cell_written" else (answer,)
    snips = bytearray(code)
    if mutation == "snip_written":
        snips[0] ^= 0xFF
    if arm == "c":
        pops = (packed(x / DIV), packed(TEN))
    else:
        pops = (POP_SEED, POP_SEED)
    if mutation == "pops_keep_sentinel":
        pops = (POP_SEED, POP_SEED)
    elif mutation == "pops_are_swapped":
        pops = (pops[1], pops[0])
    elif mutation == "pops_use_x_minus_add":
        pops = (packed((x - ADD) / DIV), packed(TEN))
    elif mutation == "pops_are_the_answers":
        pops = (packed(float_of(answer)),) * 2
    kept = dict((name, incoming[name]) for name in REGISTERS)
    kept["eax"] = (incoming["eax"] & 0xFFFF0000) | (last_status & 0xFFFF)
    if mutation == "eax_keeps_incoming":
        kept["eax"] = incoming["eax"]
    elif mutation == "eax_is_answer":
        kept["eax"] = used
    elif mutation == "ecx_is_zero":
        kept["ecx"] = 0
    elif mutation == "ebx_is_zero":
        kept["ebx"] = 0
    elif mutation == "edx_is_zero":
        kept["edx"] = 0
    elif mutation == "esi_not_kept":
        kept["esi"] = 0x7A061C
    elif mutation == "edi_not_kept":
        kept["edi"] = 0
    elif mutation == "ebp_not_kept":
        kept["ebp"] = 0
    # the FSTP and FLD of the arms leave the condition bits of the last comparison
    # in the status word, so the answer leaves with them still set
    status = STATUS_AT_RETURN | FLAGS[first if arm == "a" else second]
    if mutation == "status_empty":
        status = 0
    elif mutation == "status_top_off_by_one":
        status = ((TOP_AT_RETURN - 1) & 7) << 11
    elif mutation == "status_is_first_top":
        status = TOP_FIRST << 11
    elif mutation == "status_drops_the_flags":
        status = STATUS_AT_RETURN
    esp = ENTRY_ESP + 8        # the RET 0x4 pops the return word and the argument
    if mutation == "esp_off_by_four":
        esp -= 4
    elif mutation == "esp_off_by_eight":
        esp -= 8
    result = {"events": events, "ax1": ax1, "ax2": ax2, "slots": tuple(slots),
              "below": bytes(below), "above": above_image(seed, slots, extras),
              "scratch": scratch, "cells": cells, "snips": bytes(snips),
              "pops": pops, "status": status, "st0": used, "esp": esp}
    result.update(kept)
    return result


OBSERVABLES = ("events", "ax1", "ax2", "slots", "below", "above", "scratch",
               "cells", "snips", "pops", "status", "st0", "esp") + REGISTERS

MUTATIONS = ("arm_a_is_b", "arm_c_needs_greater", "arm_a_is_zero", "arm_b_is_one",
             "st0_is_argument", "answer_is_zero", "event_not_recorded",
             "event_site_off_by_one", "event_esp_delta_zero", "event_argument_is_zero",
             "event_ebp_is_incoming", "event_eax_is_answer", "ax1_is_the_second",
             "ax1_not_recorded", "ax2_top_off_by_one", "ax2_when_arm_a",
             "slot_keeps_argument", "slot_is_zero", "slot_written_in_arm_a",
             "above_caller_written", "saved_ebp_missing", "below_written",
             "site_written_in_arm_a", "heap_written", "cell_written", "snip_written",
             "pops_keep_sentinel", "pops_are_swapped", "pops_use_x_minus_add",
             "pops_are_the_answers", "eax_keeps_incoming", "eax_is_answer",
             "ecx_is_zero", "ebx_is_zero",
             "edx_is_zero", "esi_not_kept", "edi_not_kept", "ebp_not_kept",
             "status_empty", "status_top_off_by_one", "status_is_first_top",
             "status_drops_the_flags",
             "esp_off_by_four", "esp_off_by_eight")


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if key in ("below", "above", "scratch"):
        for index in range(min(len(got), len(want))):
            if got[index] != want[index]:
                return (f"first difference at +0x{index:x}: got=0x{got[index]:02x} "
                        f"want=0x{want[index]:02x} (length {len(got)}/{len(want)})")
        return f"length got={len(got)} want={len(want)}"
    if isinstance(got, int) and isinstance(want, int):
        return f"got=0x{got:08x} want=0x{want:08x}"
    return f"got={got!r} want={want!r}"


def check(exe, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rig = Rig(str(exe))
    rng = random.Random(seed)
    cases = fixed_cases()
    cases.extend(random_case(rng) for _ in range(max(0, count - len(cases))))
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model(case, rig.code, mutation)
        for key in OBSERVABLES:
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} inputs={case!r} {key}: "
                        f"{describe(key, got[key], want[key])}")
        if got["eip"] != emu.RET_MAGIC:
            return f"case {number} FUN_{FUNC:08x} did not return: eip={got['eip']:08x}"
        if got["esp"] != ENTRY_ESP + 8:
            return (f"case {number} FUN_{FUNC:08x} left esp={got['esp']:08x} "
                    f"want={ENTRY_ESP + 8:08x}")
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=300)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count < 1:
        raise SystemExit("--count must be at least 1")
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    fixed = len(fixed_cases())
    difference = check(exe, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {max(args.count, fixed)} cases for FUN_{FUNC:08x} {NAME} ({fixed} of them fixed)")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(exe, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()