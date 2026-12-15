# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_0060b0b0 of game.exe 1.14d, the CelDataHash node unlink-and-release
against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python celdatahash_node_unlink_release.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0060b0b0

`FUN_0060b0b0` is 114 bytes. `Disasm 0x60b0b0 0x60b126` on 2026-12-11:

    0060b0b0  PUSH EBP
    0060b0b1  MOV EBP,ESP
    0060b0b3  MOV EAX,dword ptr [EBP + 0x8]
    0060b0b6  TEST EAX,EAX
    0060b0b8  JNZ 0x0060b0d9
    0060b0ba  PUSH 0xb2
    0060b0bf  CALL 0x00408090
    0060b0c4  PUSH EAX
    0060b0c5  PUSH 0x6cc837
    0060b0ca  CALL 0x00408a60
    0060b0cf  ADD ESP,0xc
    0060b0d2  PUSH -0x1
    0060b0d4  CALL 0x00681e09
    0060b0d9  PUSH ESI
    0060b0da  MOV ESI,dword ptr [EAX + 0x28]
    0060b0dd  TEST ESI,ESI
    0060b0df  PUSH EDI
    0060b0e0  JZ 0x0060b0e8
    0060b0e2  MOV EDI,dword ptr [EAX + 0x2c]
    0060b0e5  MOV dword ptr [ESI + 0x2c],EDI
    0060b0e8  MOV ESI,dword ptr [EAX + 0x2c]
    0060b0eb  TEST ESI,ESI
    0060b0ed  JZ 0x0060b0f5
    0060b0ef  MOV EDI,dword ptr [EAX + 0x28]
    0060b0f2  MOV dword ptr [ESI + 0x28],EDI
    0060b0f5  MOV ESI,dword ptr [EAX]
    0060b0f7  CMP dword ptr [EDX + ESI*0x4 + 0x800],EAX
    0060b0fe  LEA EDX,[EDX + ESI*0x4 + 0x800]
    0060b105  JNZ 0x0060b10c
    0060b107  MOV ESI,dword ptr [EAX + 0x2c]
    0060b10a  MOV dword ptr [EDX],ESI
    0060b10c  PUSH 0x0
    0060b10e  PUSH 0x3a
    0060b110  PUSH 0x6e5f58
    0060b115  MOV EDX,EAX
    0060b117  CALL 0x0040b480
    0060b11c  POP EDI
    0060b11d  POP ESI
    0060b11e  POP EBP
    0060b11f  RET 0x4

Reading: one stack word (the node, `RET 0x4`) and the slot-table base in
`EDX`. A null node is fatal through the assert trio (`FUN_00408090` answers
the call site `0x60b0c4`, `FUN_00408a60` takes the word `0x6cc837` and line
`0xb2`, `FUN_00681e09(-1)` ends the run). Otherwise the node's `+0x28`/`+0x2c`
linked pair unwires: a present prev takes the node's next at its `+0x2c`, a
present next takes the node's prev at its `+0x28`. The bucket slot at
`EDX + word[node]*4 + 0x800`, when it holds the node, takes the node's next
(the sibling `celdatahash_node_release` at `0x60aeb0` does the same slot step
without the unlink). Then `FUN_0040b480` frees: `EDX` the node, the stack
words `".\\SRC\\CelDataHash.cpp"` (`0x6e5f58`), `0x3a` and `0`, the callee
popping them, with the incoming `ECX` riding along. The thunk at `0x5fe1d0`
(the only reference `XrefsTo 0x60b0b0` on 2026-12-11 lists) zeroes `[node+0x24]`
and passes `0x88cb20` as the table base.

The oracle hooks the free and the trio and writes the node, prev, next and
slot into fixed heap regions, the table base placed so the bucket lands on
the slot region. The observables of a case: the ordered calls, how the run
ended, the exit word and ESP, the seven registers, the ESP, the prev, next,
slot and node region bytes after the run, the 0x20 bytes below the entry ESP,
the bytes above it, a guard and the EIP. `--mutation-check` plants one defect
at a time in the model and requires each of them to be caught. Checks
game.exe only.

No d2d counterpart (not compared): the CelDataHash node has no port here.
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_EBP,
                               UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EDI,
                               UC_X86_REG_ESI, UC_X86_REG_ESP, UC_X86_REG_EIP)

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x0060B0B0
NAME = "celdatahash_node_unlink_release"
STOCK = (
    "558bec8b450885c0751f68b2000000e8"
    "cccfdfff506837c86c00e891d9dfff83"
    "c40c6affe8306d0700568b702885f657"
    "74068b782c897e2c8b702c85f674068b"
    "7828897e288b303984b2000800008d94"
    "b20008000075058b702c89326a006a3a"
    "68585f6e008bd0e86403e0ff5f5e5dc2"
    "0400"
)

FREE = 0x40B480                          # the free, EDX the node, three words
ASSERT_CALLER = 0x408090                 # the trio's caller-address hook
DIAGNOSTIC = 0x408A60                    # the trio's diagnostic
EXIT = 0x681E09                          # the trio's exit(-1)
WORD = 0x6CC837                          # the diagnostic's word
CALLER_RETURN = 0x60B0C4                 # what the caller hook answers
DIAG_RETURN = 0x60B0CF                   # the address the diagnostic CALL left
EXIT_CALL_RETURN = 0x60B0D9              # the address the exit CALL left
FREE_CALL_RETURN = 0x60B11C              # the address the free CALL left
LINE_NULL = 0xB2                         # the null-node fatal line
FREE_FILE = 0x6E5F58                     # ".\SRC\CelDataHash.cpp"
FREE_LINE = 0x3A                         # line 58
TABLE_BIAS = 0x800                       # the bucket array's offset in the base
ID_OFFSET = 0                            # the node's bucket id
PREV_OFFSET = 0x28                       # the node's prev
NEXT_OFFSET = 0x2C                       # the node's next
DECOY = 0x40404040                       # a slot holder that is not the node
NODE = emu.HEAP                          # the node region
NODE_SIZE = 0x100
PREV = NODE + 0x100
NEXT = NODE + 0x200
SLOT = NODE + 0x1000
SLOT_SIZE = 8
REGION = 0x40
GUARD = NODE + 0x8000                    # a buffer the entry must not touch
GUARD_SIZE = 0x20
MASK = 0xFFFFFFFF
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 8                  # the return address plus one word
ESP_AFTER_RET = ENTRY_ESP + 8            # RET 0x4 pops the return and the word
EXIT_ESP = ENTRY_ESP - 0xC               # where the exit hook fires
ARG_SIZE = 4                             # the stack word above the entry ESP
WINDOW = 0x20                            # below covers the frame's stale words
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")
REGISTER = {"eax": UC_X86_REG_EAX, "ebx": UC_X86_REG_EBX, "ecx": UC_X86_REG_ECX,
            "edx": UC_X86_REG_EDX, "esi": UC_X86_REG_ESI, "edi": UC_X86_REG_EDI,
            "ebp": UC_X86_REG_EBP}
ENTRY_REGISTERS = ("eax", "ebx", "esi", "edi", "ebp")   # what regs supplies


class Fatal(Exception):
    """The exit(-1) the null-node arm ends on."""


MUTATIONS = ("null_node_ignored", "null_node_line_is_wrong",
             "caller_call_missing", "caller_address_is_wrong",
             "diagnostic_word_is_wrong", "diagnostic_args_swapped",
             "diagnostic_call_missing", "exit_word_is_zero",
             "exit_site_is_wrong", "prev_unlink_missing", "next_unlink_missing",
             "prev_unlink_writes_node", "next_unlink_writes_node",
             "prev_unlink_offset_is_0x28", "next_unlink_offset_is_0x2c",
             "slot_update_missing", "slot_update_is_zero",
             "slot_update_is_prev", "slot_always_updated",
             "slot_bias_is_wrong", "free_call_missing", "free_args_swapped",
             "free_line_is_wrong", "free_file_is_wrong", "free_flag_is_one",
             "free_result_is_zero", "eax_is_zero_on_return",
             "esi_not_restored", "edi_not_restored", "ebx_not_restored",
             "ebp_is_zero", "ecx_is_zero_on_return",
             "edx_is_table_base_on_return", "saved_esi_missing",
             "saved_edi_missing", "free_words_missing", "esp_is_the_entry",
             "esp_is_entry_plus_four", "node_bytes_are_zero", "below_written",
             "above_written", "guard_written")


def pattern(size, seed):
    """A block with no zero byte in it, so a stored 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return struct.pack("<I", value & MASK)


def incoming_of(seed):
    """The registers the entry sees beyond ECX and EDX."""
    low = seed & 0xFFFF
    return {"eax": 0x1A000000 + low, "ebx": 0x2B000000 + low,
            "esi": 0x5E000000 + low, "edi": 0x6F000000 + low,
            "ebp": 0x7FFE0000 + low}


def fixed_cases():
    """(seed, node, id, prev, next, slot holds the node, ECX, free answer):
    the null node, the wired pair with and without the slot, one-sided pairs,
    a high id, a null next the slot takes, boundary answers."""
    return ((1, False, 0, True, True, True, 0x11111111, 0),
            (2, True, 0, True, True, True, 0x22222222, 0),
            (3, True, 5, True, True, False, 0x33333333, 7),
            (4, True, 1, False, True, True, 0x44444444, -3 & MASK),
            (5, True, 2, True, False, True, 0x55555555, 1),
            (6, True, 3, False, False, False, 0x66666666, 0),
            (7, True, 63, True, True, True, 0x77777777, 0x1234),
            (8, True, 4, True, False, False, 0x88888888, 9),
            (9, True, 7, False, True, True, 0x99999999, 0),
            (10, True, 8, True, True, True, 0xAAAAAAAA, 0x80000000),
            (11, False, 9, False, False, True, 0xBBBBBBBB, 5),
            (12, True, 15, True, True, False, 0x55555555, 2))


def random_case(rng):
    """A seed, the node null one case in six, an id below 64, the pair and
    the slot holder at random and a random free answer."""
    return (rng.getrandbits(16), rng.randrange(6) != 0, rng.randrange(64),
            rng.randrange(2) == 0, rng.randrange(2) == 0, rng.randrange(2) == 0,
            rng.getrandbits(32), rng.getrandbits(32))


def parts_of(case):
    """The node, prev, next and table base addresses a case lays out."""
    (seed, node, bucket, prev, nxt, holds, ecx, answer) = case
    node_addr = NODE if node else 0
    prev_addr = PREV if prev else 0
    next_addr = NEXT if nxt else 0
    table_base = (SLOT - TABLE_BIAS - bucket * 4) & MASK
    return node_addr, prev_addr, next_addr, table_base


def triad_calls(line, mutation):
    """The assert trio the null-node arm runs."""
    calls = []
    if mutation == "null_node_line_is_wrong":
        line = 0xB3
    if mutation != "caller_call_missing":
        site = 0x60B0C5 if mutation == "caller_address_is_wrong" else CALLER_RETURN
        calls.append(("caller", (line,)))
    else:
        site = CALLER_RETURN
    if mutation != "diagnostic_call_missing":
        word = 0x6CC836 if mutation == "diagnostic_word_is_wrong" else WORD
        if mutation == "diagnostic_args_swapped":
            calls.append(("diagnostic", (site, word, line)))
        else:
            calls.append(("diagnostic", (word, site, line)))
    if mutation == "exit_word_is_zero":
        calls.append(("exit", (0,)))
    else:
        calls.append(("exit", (0xFFFFFFFF,)))
    return calls


def free_call(case, mutation):
    """The free call: ECX, the node, the file, the line and the flag."""
    (_, _, _, _, _, _, ecx, _) = case
    node_addr = parts_of(case)[0]
    file_word = 0x6E5F59 if mutation == "free_file_is_wrong" else FREE_FILE
    line = 0x3B if mutation == "free_line_is_wrong" else FREE_LINE
    flag = 1 if mutation == "free_flag_is_one" else 0
    if mutation == "free_args_swapped":
        return ("free", (node_addr, ecx, file_word, line, flag))
    return ("free", (ecx, node_addr, file_word, line, flag))


def region_bytes(seed, size, words):
    """A region's bytes: the pattern with the named word offsets set."""
    buf = bytearray(pattern(size, seed))
    for offset, value in words.items():
        buf[offset:offset + 4] = dword(value)
    return bytes(buf)


def node_bytes(case, mutation):
    """The node region after the run: the pattern with the three fields."""
    (seed, node, bucket, prev, nxt, holds, ecx, answer) = case
    data = bytearray(pattern(NODE_SIZE, seed))
    if node:
        data[ID_OFFSET:ID_OFFSET + 4] = dword(bucket)
        data[PREV_OFFSET:PREV_OFFSET + 4] = dword(PREV if prev else 0)
        data[NEXT_OFFSET:NEXT_OFFSET + 4] = dword(NEXT if nxt else 0)
    if mutation == "node_bytes_are_zero":
        data = bytearray(NODE_SIZE)
    return bytes(data)


def prev_bytes(case, mutation):
    """The prev region after the run."""
    (_, node, _, prev, nxt, _, _, _) = case
    words = {}
    if not node or mutation == "prev_unlink_missing":
        return region_bytes(case[0] + 1, REGION, words)
    if prev:
        value = NEXT if nxt else 0
        if mutation == "prev_unlink_writes_node":
            value = NODE
        if mutation == "prev_unlink_offset_is_0x28":
            words[0x28] = value
        else:
            words[0x2C] = value
    return region_bytes(case[0] + 1, REGION, words)


def next_bytes(case, mutation):
    """The next region after the run."""
    (_, node, _, prev, nxt, _, _, _) = case
    words = {}
    if not node or mutation == "next_unlink_missing":
        return region_bytes(case[0] + 2, REGION, words)
    if nxt:
        value = PREV if prev else 0
        if mutation == "next_unlink_writes_node":
            value = NODE
        if mutation == "next_unlink_offset_is_0x2c":
            words[0x2C] = value
        else:
            words[0x28] = value
    return region_bytes(case[0] + 2, REGION, words)


def slot_bytes(case, mutation):
    """The slot region after the run: the pattern, the holder or the update."""
    (_, node, bucket, prev, nxt, holds, _, _) = case
    words = {}
    node_addr = NODE if node else 0
    holder = node_addr if holds else DECOY
    updated = holds and node
    if mutation == "slot_always_updated":
        updated = node
    if updated:
        if mutation == "slot_update_is_zero":
            words[0] = 0
        elif mutation == "slot_update_is_prev":
            words[0] = PREV if prev else 0
        else:
            words[0] = NEXT if nxt else 0
        if mutation == "slot_bias_is_wrong":
            words = {4: words[0]}
    if mutation == "slot_update_missing":
        words = {}
    data = bytearray(pattern(SLOT_SIZE, case[0] + 3))
    data[0:4] = dword(holder)
    for offset, value in words.items():
        data[offset:offset + 4] = dword(value)
    return bytes(data)


def below_bytes(seed, words, mutation):
    """The 0x20 bytes below the entry ESP: the pattern with the named words
    (offsets from the entry ESP, negative) set."""
    buf = bytearray(pattern(WINDOW, seed))
    for offset, value in words.items():
        index = WINDOW + offset
        buf[index:index + 4] = dword(value)
    if mutation == "below_written":
        buf[0:4] = dword(0)
    return bytes(buf)


def above_bytes(seed, case, mutation):
    """The entry ESP and above: the return magic, the node word and the
    pattern past them."""
    data = dword(emu.RET_MAGIC) + dword(parts_of(case)[0]) \
        + pattern(WINDOW - 2 * ARG_SIZE, seed)
    if mutation == "above_written":
        data = dword(0) + data[4:]
    return data


def guard_bytes(seed, mutation):
    data = pattern(GUARD_SIZE, seed)
    if mutation == "guard_written":
        data = bytes(GUARD_SIZE)
    return data


def registers_of(incoming, case, mutation, ended, answer):
    """The registers the run ends with, with any planted defect on top."""
    (_, node, _, _, _, _, ecx, _) = case
    registers = dict(incoming)
    registers["ecx"] = ecx
    if ended == "exit":
        registers["eax"] = 0
        registers["edx"] = parts_of(case)[3]
        registers["ebp"] = ENTRY_ESP - 4
    else:
        registers["eax"] = answer
        registers["edx"] = NODE if node else 0
        if mutation == "eax_is_zero_on_return":
            registers["eax"] = 0
        elif mutation == "free_result_is_zero":
            registers["eax"] = 0
        if mutation == "edx_is_table_base_on_return":
            registers["edx"] = parts_of(case)[3]
        if mutation == "ecx_is_zero_on_return":
            registers["ecx"] = 0
    if mutation == "esi_not_restored":
        registers["esi"] = 0
    if mutation == "edi_not_restored":
        registers["edi"] = 0
    if mutation == "ebx_not_restored":
        registers["ebx"] = 0
    if mutation == "ebp_is_zero":
        registers["ebp"] = 0
    return registers


def esp_of(mutation, ended):
    if ended == "exit":
        return EXIT_ESP
    if mutation == "esp_is_the_entry":
        return ENTRY_ESP
    if mutation == "esp_is_entry_plus_four":
        return ENTRY_ESP + 4
    return ESP_AFTER_RET


def model(case, mutation=None):
    """What the entry should leave, by which arm the case takes."""
    (seed, node, bucket, prev, nxt, holds, ecx, answer) = case
    incoming = incoming_of(seed)
    if not node and mutation != "null_node_ignored":
        calls = triad_calls(LINE_NULL, mutation)
        words = {-4: incoming["ebp"], -8: 0xFFFFFFFF,
                 -0xC: EXIT_CALL_RETURN, -0x10: WORD, -0x14: DIAG_RETURN}
        if mutation == "exit_site_is_wrong":
            words[-0xC] = 0x60B0DA
        return {"calls": tuple(calls), "ended": "exit", "exit_value": 0xFFFFFFFF,
                "exit_esp": EXIT_ESP,
                "registers": registers_of(incoming, case, mutation, "exit", answer),
                "esp": esp_of(mutation, "exit"),
                "prev": prev_bytes(case, mutation), "next": next_bytes(case, mutation),
                "slot": slot_bytes(case, mutation), "node": node_bytes(case, mutation),
                "below": below_bytes(seed, words, mutation),
                "above": above_bytes(seed, case, mutation),
                "guard": guard_bytes(seed, mutation)}
    calls = []
    if mutation != "free_call_missing":
        calls.append(free_call(case, mutation))
    words = {-4: incoming["ebp"], -8: incoming["esi"], -0xC: incoming["edi"],
             -0x10: 0, -0x14: FREE_LINE, -0x18: FREE_FILE,
             -0x1C: FREE_CALL_RETURN}
    if mutation == "free_words_missing":
        for offset in (-0x10, -0x14, -0x18):
            del words[offset]
    if mutation == "saved_esi_missing":
        del words[-8]
    if mutation == "saved_edi_missing":
        del words[-0xC]
    return {"calls": tuple(calls), "ended": "return", "exit_value": None,
            "exit_esp": None,
            "registers": registers_of(incoming, case, mutation, "return", answer),
            "esp": esp_of(mutation, "return"),
            "prev": prev_bytes(case, mutation), "next": next_bytes(case, mutation),
            "slot": slot_bytes(case, mutation), "node": node_bytes(case, mutation),
            "below": below_bytes(seed, words, mutation),
            "above": above_bytes(seed, case, mutation),
            "guard": guard_bytes(seed, mutation)}


OBSERVABLES = ("calls", "ended", "exit_value", "exit_esp", "registers", "esp",
               "prev", "next", "slot", "node", "below", "above", "guard")


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if key in ("prev", "next", "slot", "node", "below", "above", "guard"):
        for i in range(min(len(got), len(want))):
            if got[i] != want[i]:
                return (f"first difference at +0x{i:x}: got=0x{got[i]:02x} "
                        f"want=0x{want[i]:02x} (length {len(got)}/{len(want)})")
        return f"length got={len(got)} want={len(want)}"
    if key == "registers":
        for name in REGISTERS:
            if got[name] != want[name]:
                return (f"{name}: got=0x{got[name]:08x} want=0x{want[name]:08x}")
        return "registers differ but no field does"
    if isinstance(got, int) and isinstance(want, int):
        return f"got=0x{got:08x} want=0x{want:08x}"
    return f"got={got!r} want={want!r}"


class Rig:
    """One emulator running the entry with the free and the assert trio
    hooked, the node, prev, next and slot laid out in fixed regions."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        want = bytes.fromhex(STOCK)
        if bytes(machine.read(FUNC, len(want))) != want:
            raise SystemExit(f"FUN_{FUNC:08x} does not carry the {len(want)} body "
                             f"bytes the oracle rebuilds")
        machine.hook(FREE, self.on_free, 3)
        machine.hook(ASSERT_CALLER, self.on_caller, 0)
        machine.hook(DIAGNOSTIC, self.on_diagnostic, 0)
        machine.hook(EXIT, self.on_exit, 0)

    def on_free(self, current):
        """The free: ECX, the node in EDX and the three words; the seeded
        answer."""
        self.calls.append(("free", (current.mu.reg_read(UC_X86_REG_ECX),
                                    current.mu.reg_read(UC_X86_REG_EDX),
                                    current.arg(0), current.arg(1),
                                    current.arg(2))))
        return self.answer

    def on_caller(self, current):
        """The caller-address hook: the line word, answered with the call
        site."""
        self.calls.append(("caller", (current.arg(0),)))
        return CALLER_RETURN

    def on_diagnostic(self, current):
        """The diagnostic: the word, the call site and the line."""
        self.calls.append(("diagnostic", (current.arg(0), current.arg(1),
                                          current.arg(2))))
        return 0

    def on_exit(self, current):
        """exit(-1): the word, then the run ends here."""
        self.calls.append(("exit", (current.arg(0),)))
        raise Fatal()

    def run(self, case):
        """(seed, node, id, prev, next, slot holds the node, ECX, free answer)."""
        (seed, node, bucket, prev, nxt, holds, ecx, answer) = case
        machine = self.machine
        mu = machine.mu
        incoming = incoming_of(seed)
        self.calls = []
        self.answer = answer
        node_addr, prev_addr, next_addr, table_base = parts_of(case)
        mu.mem_write(NODE, pattern(NODE_SIZE, seed))
        if node:
            machine.w32(NODE + ID_OFFSET, bucket)
            machine.w32(NODE + PREV_OFFSET, prev_addr)
            machine.w32(NODE + NEXT_OFFSET, next_addr)
        mu.mem_write(PREV, pattern(REGION, seed + 1))
        mu.mem_write(NEXT, pattern(REGION, seed + 2))
        mu.mem_write(SLOT, pattern(SLOT_SIZE, seed + 3))
        machine.w32(SLOT, node_addr if holds else DECOY)
        mu.mem_write(GUARD, pattern(GUARD_SIZE, seed))
        mu.mem_write(ENTRY_ESP - WINDOW, pattern(WINDOW, seed))
        mu.mem_write(ENTRY_ESP + 2 * ARG_SIZE, pattern(WINDOW - 2 * ARG_SIZE, seed))
        try:
            machine.call(FUNC, node_addr, ecx=ecx, edx=table_base,
                         regs=dict((name, incoming[name])
                                   for name in ENTRY_REGISTERS))
            ended = "return"
        except Fatal:
            ended = "exit"
        return {"calls": tuple(self.calls), "ended": ended,
                "exit_value": 0xFFFFFFFF if ended == "exit" else None,
                "exit_esp": mu.reg_read(UC_X86_REG_ESP) if ended == "exit" else None,
                "registers": dict((name, mu.reg_read(REGISTER[name]))
                                  for name in REGISTERS),
                "esp": mu.reg_read(UC_X86_REG_ESP),
                "prev": bytes(mu.mem_read(PREV, REGION)),
                "next": bytes(mu.mem_read(NEXT, REGION)),
                "slot": bytes(mu.mem_read(SLOT, SLOT_SIZE)),
                "node": bytes(mu.mem_read(NODE, NODE_SIZE)),
                "below": bytes(mu.mem_read(ENTRY_ESP - WINDOW, WINDOW)),
                "above": bytes(mu.mem_read(ENTRY_ESP, WINDOW)),
                "guard": bytes(mu.mem_read(GUARD, GUARD_SIZE)),
                "eip": mu.reg_read(UC_X86_REG_EIP)}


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
        for key in OBSERVABLES:
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} seed=0x{case[0]:02x} "
                        f"node={case[1]} id={case[2]} "
                        f"{key}: {describe(key, got[key], want[key])}")
        if want["ended"] == "return" and got["eip"] != emu.RET_MAGIC:
            return (f"case {number} FUN_{FUNC:08x} did not return: "
                    f"eip=0x{got['eip']:08x}")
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
    print(f"ok: {max(args.count, len(fixed_cases()))} cases for FUN_{FUNC:08x} {NAME} ({fixed} of them fixed)")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(exe, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")
        print(f"ok: {len(MUTATIONS)} mutations caught")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())