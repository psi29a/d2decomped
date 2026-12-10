# SPDX-License-Identifier: GPL-3.0-or-later
"""The float log and pow wrappers of game.exe 1.14d, against a model from their
disassembly.

Run: cd tools/emu && .venv/bin/python float_log_pow.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00516570
# gaps-runs: FUN_00516590
# gaps-runs: FUN_005165b0
# gaps-runs: FUN_005165d0

`FUN_00516570` (21 bytes) takes one 32-bit float on the stack, calls `crt_log`
(names.tsv 00687ac0) with it and hands the answer back in ST0, `FUN_00516590`
(24 bytes) takes two and calls `crt_pow` (names.tsv 00687c10), and `FUN_005165b0`
(19 bytes) and `FUN_005165d0` (22 bytes) repeat those two bodies over a plain
`RET`, so their callers clean the operand words (the bytes from `DumpBytes
0x516570 0x5165e6 0x10`, 2026-12-08). This file is the family's oracle.

    00516570  PUSH EBP                       ; 55
    00516571  MOV EBP,ESP                    ; 8b ec
    00516573  FLD float ptr [EBP + 0x8]      ; d9 45 08
    00516576  CALL 0x00687ac0                ; e8 45 15 17 00   crt_log, no stack word
    0051657b  FSTP float ptr [EBP + 0x8]     ; d9 5d 08     the answer over the argument
    0051657e  FLD float ptr [EBP + 0x8]      ; d9 45 08
    00516581  POP EBP                        ; 5d
    00516582  RET 0x4                        ; c2 04 00

    005165b0  PUSH EBP                       ; 55
    005165b1  MOV EBP,ESP                    ; 8b ec
    005165b3  FLD float ptr [EBP + 0x8]      ; d9 45 08
    005165b6  CALL 0x00687ac0                ; e8 05 15 17 00   crt_log, no stack word
    005165bb  FSTP float ptr [EBP + 0x8]     ; d9 5d 08     the answer over the argument
    005165be  FLD float ptr [EBP + 0x8]      ; d9 45 08
    005165c1  POP EBP                        ; 5d
    005165c2  RET                            ; c3             the caller cleans

    00516590  PUSH EBP                       ; 55
    00516591  MOV EBP,ESP                    ; 8b ec
    00516593  FLD float ptr [EBP + 0x8]      ; d9 45 08
    00516596  FLD float ptr [EBP + 0xc]      ; d9 45 0c
    00516599  CALL 0x00687c10                ; e8 72 16 17 00   crt_pow, no stack word
    0051659e  FSTP float ptr [EBP + 0x8]     ; d9 5d 08     the answer over the first one
    005165a1  FLD float ptr [EBP + 0x8]      ; d9 45 08
    005165a4  POP EBP                        ; 5d
    005165a5  RET 0x8                        ; c2 08 00

    005165d0  PUSH EBP                       ; 55
    005165d1  MOV EBP,ESP                    ; 8b ec
    005165d3  FLD float ptr [EBP + 0x8]      ; d9 45 08
    005165d6  FLD float ptr [EBP + 0xc]      ; d9 45 0c
    005165d9  CALL 0x00687c10                ; e8 32 16 17 00   crt_pow, no stack word
    005165de  FSTP float ptr [EBP + 0x8]     ; d9 5d 08     the answer over the first one
    005165e1  FLD float ptr [EBP + 0x8]      ; d9 45 08
    005165e4  POP EBP                        ; 5d
    005165e5  RET                            ; c3             the caller cleans

The callee's own body is not run: the oracle hooks `crt_log` and `crt_pow`, each
answering a fresh value per case carried in the case, so the run shows which of
the two a function called and a model that expects the other one's answer
differs. A hook reads the call site (the return word at `[ESP]`) and the operand
words (`[ESP + 12]`, `[ESP + 16]`) from the emulated stack, saves the return word
in a cell and points the stub at a heap snippet; that snippet pushes the saved
word back where the `CALL` left it, pops as many register-stack entries as this
callee takes operands, pushes the case's answer and jumps to the address this
function's `CALL` returns to. It writes no register, so the seven the case reads
after the return are the seven the wrapper had. Popping the operands and pushing
one answer is the convention game.exe's own code assumes: `FUN_00516670` pushes
two operands, `CALL 0x00687c10` and ends on `FSTP float ptr [EBP + 0x8]` /
`FLD float ptr [EBP + 0x8]` / `RET 0x4` like `FUN_005165d0`, and its three exits
come back with the register stack one entry below where it was entered.

The observables of a case: the hook event (the callee, the return address, the
`ESP` at the call, the operand words it read, the seven registers it saw), the
argument words after the call, the 0x40 bytes below and at the entry `ESP` (the
word the `CALL` pushed and the saved `EBP` included), the seven registers, `ESP`,
`EIP == emu.RET_MAGIC`, the cells the hook popped the operands into, the answer
cells and the snippet blocks, a heap buffer, and the x87 state after the call
(`FNSTSW AX` gives the status word, whose TOP field is 7 for the one entry the
call leaves, and `FSTP dword [EBP]` puts ST0 in a cell and pops that entry, so
the next case starts on the stack it was entered with). The second argument word
keeps the value the case pushed: the `FSTP` writes the answer over the first slot
only. A plain `RET` pops only the return word, so `ESP` comes back 4 bytes above the
entry `ESP` in `FUN_005165b0` and in `FUN_005165d0`; the log's one operand
word and the pow's two stay for the caller, and the answer still lands in the
first of them.

`--mutation-check` plants one defect at a time in the model: the event
(`call_site_off_by_one`, `event_esp_delta_zero`, `event_eax_is_answer`,
`event_ebp_is_incoming`, `event_argument_is_zero`, `event_callee_is_other`), the
store (`slot_keeps_argument`, `slot_is_zero`, `slot_is_second_argument`,
`store_at_next_word`, `second_word_cleared`, `above_caller_written`), the x87
answer (`st0_is_argument`, `st0_is_zero`, `status_empty`, `fstp_not_popping`,
`answer_is_other_callee`), the pops (`pops_keep_sentinel`, `pops_are_answers`),
the registers (`eax_is_answer`, `ecx_is_zero`, `ebx_is_zero`, `edx_is_zero`,
`esi_not_kept`, `edi_not_kept`, `ebp_not_kept`), the frame (`saved_ebp_missing`,
`below_written`, `heap_written`, `cell_written`, `snip_written`) and the `ESP`
(`esp_off_by_four`, `esp_off_by_eight`); the run prints one `caught` line each.

The fixed cases take their operand words and answers from the boundary patterns
(0.0 and -0.0, the smallest subnormal, the smallest normal, 1.0 and -1.0, 2.0,
the largest finite, the infinities, a quiet NaN, a signalling NaN, the word
edges), with the second operand, the two answers and the registers taken at fixed
offsets so that no case has an operand equal to its answer; the random cases draw
any dword and take a boundary pattern now and then. The round trip through the
80-bit register keeps the payload of those patterns, which is why the answer bits
come back unchanged.

`d2d` has no counterpart of these functions (not compared).
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn import x86_const
from unicorn.x86_const import (UC_X86_REG_AX, UC_X86_REG_EAX, UC_X86_REG_EBX,
                               UC_X86_REG_EBP, UC_X86_REG_ECX, UC_X86_REG_EDX,
                               UC_X86_REG_EDI, UC_X86_REG_ESI, UC_X86_REG_ESP,
                               UC_X86_REG_EIP)

import emu

LOG = 0x687AC0                      # crt_log: one operand, names.tsv 00687ac0
POW = 0x687C10                      # crt_pow: two operands, names.tsv 00687c10
CALLEES = (LOG, POW)
ARITY = {LOG: 1, POW: 2}
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
# (function, name, the callee it calls, the bytes it pops of its argument words)
FUNCS = ((0x516570, "float_log_ret4", LOG,
          bytes.fromhex("558becd94508e845151700d95d08d945085dc20400"), 4),
         (0x516590, "float_pow_ret8", POW,
          bytes.fromhex("558becd94508d9450ce872161700d95d08d945085dc20800"), 8),
         (0x5165b0, "float_log_caller_cleans", LOG,
          bytes.fromhex("558becd94508e805151700d95d08d945085dc3"), 0),
         (0x5165d0, "float_pow_caller_cleans", POW,
          bytes.fromhex("558becd94508d9450ce832161700d95d08d945085dc3"), 0),)
ROWS = {func: (name, callee, clean) for func, name, callee, _, clean in FUNCS}
SITE = {1: 0xB, 2: 0xE}             # the return word the CALL leaves, from the start
PUSH_WORD = bytes.fromhex("ff35")   # PUSH dword [disp32]: the return word the hook saved
POP_ESP = bytes.fromhex("83c404")   # ADD ESP, 4: back over the word the PUSH wrote
JMP_REL = bytes.fromhex("e9")       # JMP rel32: on to the address this CALL returns to
FSTP_CELL = bytes.fromhex("d91d")   # FSTP dword [disp32]: pops an operand into a cell
FLD_CELL = bytes.fromhex("d905")    # FLD dword [disp32]: pushes the cell's float
FSTP = bytes.fromhex("d95d00c3")    # FSTP dword [EBP]; RET: reads ST0 into a cell
FNSTSW = bytes.fromhex("dfe0c3")    # FNSTSW AX; RET: reads the status word, TOP in it
MASK = 0xFFFFFFFF
WINDOW = 0x40                       # the watched stack region below, and at, the entry ESP
SCRATCH = 0x80
CELL_SIZE = 32
BLOCK_SIZE = 64
CELL_SEED = 0xDEADBEEF
CALL_LIMIT = 100000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000     # where emu.Emu.call starts
PROBE_ESP = SP_INIT - 4              # the probe snippets return to emu.RET_MAGIC from here
TOP_AT_RETURN = 7                   # the status word's TOP field: one entry on the stack
STATUS_AT_RETURN = TOP_AT_RETURN << 11
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")
# 0.0 and -0.0, the smallest subnormal, the smallest normal, 1.0 and -1.0, 2.0,
# the largest finite, the infinities, a quiet NaN, a signalling NaN, the word edges
PATTERNS = (0x00000000, 0x80000000, 0x00000001, 0x00800000, 0x3F800000,
            0xBF800000, 0x40000000, 0x7F7FFFFF, 0x7F800000, 0xFF800000,
            0x7FC00000, 0x7FA00000, 0x80000001, 0x7FFFFFFF, 0xFFFFFFFF,
            0x3F000000)


def pattern(size, seed):
    """A block with no zero byte in it, so a stored 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return struct.pack("<I", value & MASK)


def entry_esp_of(func):
    """Where emu.call leaves ESP: the return word plus the arity operand words."""
    return SP_INIT - 4 * (1 + ARITY[ROWS[func][1]])


def pop_value(index, seed):
    """What a pop cell holds before the call, so a pop that did not happen shows."""
    return 0x13570000 + 0x1111 * index + (seed & 0x7F)


def snippet_of(cells, pops, saved, site, block):
    """The bytes of the block a hook jumps to for one callee: it puts the word
    the CALL pushed back where the CALL left it, pops as many register-stack
    entries as this callee takes operands, pushes the cell's answer and jumps to
    the address this function's CALL returns to. It writes no register."""
    code = PUSH_WORD + dword(saved)
    code += b"".join(FSTP_CELL + dword(address) for address in pops)
    code += FLD_CELL + dword(cells) + POP_ESP
    return code + JMP_REL + dword(site - (block + len(code) + 5))


class Rig:
    """One emulator with both CRT functions hooked; each case re-rolls the two
    answers, the operands, the frame and the sentinels."""

    def __init__(self, exe, func, mutation=None):
        self.machine = emu.Emu(exe)
        machine = self.machine
        stock = dict((f, b) for f, _, _, b, _ in FUNCS)[func]
        if bytes(machine.read(func, len(stock))) != stock:
            raise SystemExit(f"FUN_{func:08x} is not the {len(stock)} bytes the oracle rebuilds")
        self.func, self.mutation = func, mutation
        self.name, self.callee, self.clean = ROWS[func]
        self.arity = ARITY[self.callee]
        self.entry_esp = entry_esp_of(func)
        self.cells, self.pops, self.blocks, self.saved = {}, {}, {}, {}
        self.code = {}
        for target in CALLEES:
            self.cells[target] = machine.alloc(CELL_SIZE)
            self.pops[target] = [machine.alloc(CELL_SIZE) for _ in range(ARITY[target])]
            self.saved[target] = machine.alloc(CELL_SIZE)
            self.blocks[target] = machine.alloc(BLOCK_SIZE)
            code = snippet_of(self.cells[target], self.pops[target], self.saved[target],
                              func + SITE[ARITY[target]], self.blocks[target])
            self.code[target] = code
            machine.mu.mem_write(self.blocks[target], code)
            machine.hook(target, lambda emu_obj, which=target: self.on_call(emu_obj, which), 0)
        self.scratch = machine.alloc(SCRATCH)
        self.st_cell = machine.alloc(CELL_SIZE)
        self.fstp_snip = machine.alloc(BLOCK_SIZE)
        self.fnstsw_snip = machine.alloc(BLOCK_SIZE)
        machine.mu.mem_write(self.fstp_snip, FSTP)
        machine.mu.mem_write(self.fnstsw_snip, FNSTSW)
        self.events = ()

    def blocks_of(self):
        """The rig's blocks per callee, so the model can rebuild the snippets."""
        return dict((target, {"code": self.code[target]}) for target in CALLEES)

    def on_call(self, machine, target):
        """The hooked callee: record the call site and the operands it was given,
        then run into the snippet that pops its operands and pushes the answer."""
        mu = machine.mu
        esp = mu.reg_read(UC_X86_REG_ESP)
        site = machine.r32(esp)
        operands = tuple(machine.r32(esp + 12 + 4 * index) for index in range(ARITY[target]))
        self.events += ((target, site, esp - self.entry_esp, operands,
                         mu.reg_read(UC_X86_REG_ECX), mu.reg_read(UC_X86_REG_EDX),
                         mu.reg_read(UC_X86_REG_EAX), mu.reg_read(UC_X86_REG_EBX),
                         mu.reg_read(UC_X86_REG_ESI), mu.reg_read(UC_X86_REG_EDI),
                         mu.reg_read(UC_X86_REG_EBP)),)
        machine.w32(self.saved[target], site)
        machine.w32(esp, self.blocks[target])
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
        """FNSTSW AX: the status word, whose bits 11..13 are the register stack
        top, 7 for the one entry the call leaves."""
        self.probe(self.fnstsw_snip)
        return self.machine.mu.reg_read(UC_X86_REG_AX)

    def read_st0(self):
        """FSTP dword [EBP] with EBP the cell: the cell takes ST0 and the entry is
        popped, so the reads leave the register stack where the call found it."""
        self.machine.w32(self.st_cell, CELL_SEED)
        self.probe(self.fstp_snip, self.st_cell)
        return self.machine.r32(self.st_cell)

    def run(self, case):
        """(first, second, answers, incoming, seed): set the state, call the
        function with its operand words, and return what it did and left behind."""
        (first, second, answers, incoming, seed) = case
        machine = self.machine
        mu = machine.mu
        operands = (first,) if self.arity == 1 else (first, second)
        self.events = ()
        machine.mu.mem_write(self.entry_esp - WINDOW, pattern(WINDOW, seed))
        machine.mu.mem_write(self.entry_esp, pattern(WINDOW, (seed + 1) & 0x7F))
        machine.mu.mem_write(self.entry_esp - 4, dword(incoming["ebp"]))
        machine.mu.mem_write(self.scratch, pattern(SCRATCH, (seed + 2) & 0x7F))
        for index, target in enumerate(CALLEES):
            machine.mu.mem_write(self.cells[target], dword(answers[index]))
            for slot, address in enumerate(self.pops[target]):
                machine.mu.mem_write(address, dword(pop_value(slot, seed)))
        machine.call(self.func, *operands, limit=CALL_LIMIT,
                     regs=dict((name, incoming[name]) for name in REGISTERS))
        result = {
            "events": self.events,
            "slots": tuple(machine.r32(self.entry_esp + 4 + 4 * index)
                           for index in range(self.arity)),
            "below": bytes(machine.read(self.entry_esp - WINDOW, WINDOW)),
            "above": bytes(machine.read(self.entry_esp, WINDOW)),
            "scratch": bytes(machine.read(self.scratch, SCRATCH)),
            "cells": tuple(machine.r32(self.cells[target]) for target in CALLEES),
            "snips": tuple(bytes(machine.read(self.blocks[target], BLOCK_SIZE))
                           for target in CALLEES),
            "pops": tuple(machine.r32(address) for address in self.pops[self.callee]),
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
    """Sixteen operand pairs from the boundary patterns, with the second operand,
    the two answers and the registers taken at fixed offsets so that no case has
    an operand equal to its answer; each case gets its own seed."""
    return [(PATTERNS[index], PATTERNS[(index + 1) % len(PATTERNS)],
             (PATTERNS[(index + 6) % len(PATTERNS)], PATTERNS[(index + 11) % len(PATTERNS)]),
             incoming_of(index, PATTERNS[(index + 6) % len(PATTERNS)]), index + 3)
            for index in range(len(PATTERNS))]


def random_case(rng):
    """Random operand words and two answers that differ, a boundary pattern now
    and then, and registers that keep EBP nonzero."""
    def operand():
        return rng.choice(PATTERNS) if rng.randrange(4) == 0 else rng.getrandbits(32)

    first, second = operand(), operand()
    answer = rng.getrandbits(32)
    other = (answer + rng.getrandbits(8) + 1) & MASK
    index = rng.getrandbits(8)
    incoming = dict((name, rng.getrandbits(32)) for name in REGISTERS)
    incoming["eax"] = (answer ^ rng.getrandbits(32)) & MASK
    incoming["ebp"] = (incoming["ebp"] | 1) & MASK       # the saved word stays nonzero
    return (first, second, (answer, other), incoming, index)


def above_image(seed, slots, extras=()):
    """The region at and above the entry ESP as the call should leave it: the
    pattern, the return word, the argument words and any extra write."""
    data = bytearray(pattern(WINDOW, (seed + 1) & 0x7F))
    data[0:4] = dword(emu.RET_MAGIC)
    for offset, value in [(4 + 4 * index, value) for index, value in enumerate(slots)]:
        data[offset:offset + 4] = dword(value)
    for offset, value in extras:
        data[offset:offset + 4] = dword(value)
    return bytes(data)


def model(func, case, blocks, mutation=None):
    """What the function should do, from the disassembly and the case inputs only:
    the answers are inputs of the model, never values read back from the hooks.
    ``blocks`` maps each callee to the snippet bytes the rig wrote there, so the
    model expects the block the run jumped through and not a copy of its state."""
    (first, second, answers, incoming, seed) = case
    name, callee, clean = ROWS[func]
    arity = ARITY[callee]
    other = POW if callee == LOG else LOG
    used = answers[0] if callee == LOG else answers[1]
    wrong = answers[1] if callee == LOG else answers[0]
    if mutation == "answer_is_other_callee":
        used = wrong
    slots = [used] + ([second] if arity == 2 else [])
    extras = []
    if mutation == "slot_keeps_argument":
        slots = [first] + ([second] if arity == 2 else [])
    elif mutation == "slot_is_zero":
        slots = [0] + ([second] if arity == 2 else [])
    elif mutation == "slot_is_second_argument":
        slots = [second] + ([second] if arity == 2 else [])
    elif mutation == "store_at_next_word":
        slots = [first] + ([second] if arity == 2 else [])
        extras = [((arity + 1) * 4, used)]
    elif mutation == "second_word_cleared":
        slots = [used, 0] if arity == 2 else [used]
        extras = [] if arity == 2 else [(8, 0)]
    if mutation == "above_caller_written":
        extras = list(extras) + [((arity + 1) * 4, used)]
    operands = (first,) if arity == 1 else (first, second)
    event = (other if mutation == "event_callee_is_other" else callee,
             func + SITE[arity] + 1 if mutation == "call_site_off_by_one" else func + SITE[arity],
             0 if mutation == "event_esp_delta_zero" else -8,
             (0,) + operands[1:] if mutation == "event_argument_is_zero" else operands,
             incoming["ecx"], incoming["edx"],
             used if mutation == "event_eax_is_answer" else incoming["eax"],
             incoming["ebx"], incoming["esi"], incoming["edi"],
             incoming["ebp"] if mutation == "event_ebp_is_incoming"
             else entry_esp_of(func) - 4)
    below = bytearray(pattern(WINDOW, seed))
    below[WINDOW - 8:WINDOW - 4] = dword(func + SITE[arity])   # the word the CALL pushed
    below[WINDOW - 4:WINDOW] = dword(incoming["ebp"])          # PUSH EBP
    if mutation == "saved_ebp_missing":
        below[WINDOW - 4:WINDOW] = pattern(WINDOW, seed)[WINDOW - 4:WINDOW]
    elif mutation == "below_written":
        below[WINDOW - 8:WINDOW - 4] = dword(used)
    scratch = pattern(SCRATCH, (seed + 2) & 0x7F)
    if mutation == "heap_written":
        scratch = scratch[:8] + b"\x00" + scratch[9:]
    cell_words = tuple(0 if mutation == "cell_written" and target == callee else answers[index]
                       for index, target in enumerate(CALLEES))
    snips = []
    for target in CALLEES:
        block = bytearray(blocks[target]["code"])
        if mutation == "snip_written" and target == callee:
            block[0] ^= 0xFF
        block.extend(b"\x00" * (BLOCK_SIZE - len(block)))
        snips.append(bytes(block))
    pops = (first,) if arity == 1 else (second, first)
    if mutation == "pops_keep_sentinel":
        pops = tuple(pop_value(index, seed) for index in range(arity))
    elif mutation == "pops_are_answers":
        pops = (used,) * arity
    kept = dict((name, incoming[name]) for name in REGISTERS)
    if mutation == "eax_is_answer":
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
    status = STATUS_AT_RETURN
    if mutation == "status_empty":
        status = 0                           # the closing FLD never pushed an entry
    elif mutation == "fstp_not_popping":
        status = ((TOP_AT_RETURN - 1) & 7) << 11      # the FSTP left its entry behind
    st0 = used
    if mutation == "st0_is_argument":
        st0 = first
    elif mutation == "st0_is_zero":
        st0 = 0
    esp = entry_esp_of(func) + 4 + clean
    if mutation == "esp_off_by_four":
        esp -= 4
    elif mutation == "esp_off_by_eight":
        esp -= 8
    result = {"events": (event,), "slots": tuple(slots),
              "below": bytes(below), "above": above_image(seed, slots, extras),
              "scratch": scratch, "cells": cell_words, "snips": tuple(snips), "pops": pops,
              "status": status, "st0": st0, "esp": esp}
    result.update(kept)
    return result


OBSERVABLES = ("events", "slots", "below", "above", "scratch", "cells", "snips",
               "pops", "status", "st0", "esp") + REGISTERS

MUTATIONS = ("call_site_off_by_one", "event_esp_delta_zero", "event_eax_is_answer",
             "event_ebp_is_incoming", "event_argument_is_zero", "event_callee_is_other",
             "slot_keeps_argument", "slot_is_zero", "slot_is_second_argument",
             "store_at_next_word", "second_word_cleared", "above_caller_written",
             "st0_is_argument", "st0_is_zero", "status_empty", "fstp_not_popping",
             "answer_is_other_callee", "pops_keep_sentinel", "pops_are_answers",
             "eax_is_answer", "ecx_is_zero", "ebx_is_zero", "edx_is_zero",
             "esi_not_kept", "edi_not_kept", "ebp_not_kept", "saved_ebp_missing",
             "below_written", "heap_written", "cell_written", "snip_written",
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


def check(exe, func, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rig = Rig(str(exe), func, mutation)
    rng = random.Random(seed)
    cases = fixed_cases()
    cases.extend(random_case(rng) for _ in range(max(0, count - len(cases))))
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model(func, case, rig.blocks_of(), mutation)
        for key in OBSERVABLES:
            if got[key] != want[key]:
                return (f"case {number} FUN_{func:08x} inputs={case!r} {key}: "
                        f"{describe(key, got[key], want[key])}")
        if got["eip"] != emu.RET_MAGIC:
            return f"case {number} FUN_{func:08x} did not return: eip={got['eip']:08x}"
        if got["esp"] != entry_esp_of(func) + 4 + ROWS[func][2]:
            return (f"case {number} FUN_{func:08x} left esp={got['esp']:08x} "
                    f"want={entry_esp_of(func) + 4 + ROWS[func][2]:08x}")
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
    for func, name, _, _, _ in FUNCS:
        difference = check(exe, func, args.seed, args.count)
        if difference:
            raise SystemExit(f"FAIL {difference}")
        print(f"ok: {max(args.count, fixed)} cases for FUN_{func:08x} {name} ({fixed} of them fixed)")
        if args.mutation_check:
            for mutation in MUTATIONS:
                caught = check(exe, func, args.seed, args.count, mutation)
                if not caught:
                    raise SystemExit(f"FAIL mutation {mutation} not caught")
                print(f"caught FUN_{func:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()