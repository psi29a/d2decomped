# SPDX-License-Identifier: GPL-3.0-or-later
"""The 0x60ab10 gfx pair unlink of game.exe 1.14d, against a model
transcribed from its disassembly.

Run: cd tools/emu && .venv/bin/python gfx_pair_unlink.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0060ab10

`FUN_0060ab10` (84 bytes, 0x60ab10..0x60ab63) takes a record in the stack word
and gives nothing back.

    0060ab10  PUSH EBP
    0060ab11  MOV EBP,ESP
    0060ab13  MOV EAX,dword ptr [EBP + 0x8]   ; the record
    0060ab16  TEST EAX,EAX
    0060ab18  JNZ 0x0060ab39
    0060ab1a  PUSH 0x141                      ; the line
    0060ab1f  CALL 0x00408090                 ; the call site
    0060ab24  PUSH EAX
    0060ab25  PUSH 0x6cc837                   ; the empty file name
    0060ab2a  CALL 0x00408a60                 ; the diagnostic
    0060ab2f  ADD ESP,0xc
    0060ab32  PUSH -0x1
    0060ab34  CALL 0x00681e09                 ; exit(-1)
    0060ab39  PUSH ESI
    0060ab3a  MOV ESI,dword ptr [EAX + 0x28]  ; the first link
    0060ab3d  TEST ESI,ESI
    0060ab3f  PUSH EDI
    0060ab40  JZ 0x0060ab48
    0060ab42  MOV EDI,dword ptr [EAX + 0x2c]  ; the second link
    0060ab45  MOV dword ptr [ESI + 0x2c],EDI
    0060ab48  MOV ESI,dword ptr [EAX + 0x2c]
    0060ab4b  TEST ESI,ESI
    0060ab4d  JZ 0x0060ab55
    0060ab4f  MOV EDI,dword ptr [EAX + 0x28]
    0060ab52  MOV dword ptr [ESI + 0x28],EDI
    0060ab55  PUSH EAX                        ; the record
    0060ab56  PUSH ECX                        ; the incoming ECX
    0060ab57  MOV ECX,EDX                     ; the incoming EDX
    0060ab59  CALL 0x0060a9d0
    0060ab5e  POP EDI
    0060ab5f  POP ESI
    0060ab60  POP EBP
    0060ab61  RET 0x4

The two links are a pair: the first link's `+0x2c` takes the second link and
the second link's `+0x28` takes the first, each behind its own null test, so a
record with one link set unwires that one side only. `FUN_0060a9d0` is the
`GfxHash.cpp` routine celcmp.md names as `FUN_00601a40`'s caller; the entry
hands it `EDX` in `ECX` and two words, the incoming `ECX` and the record.
`XrefsTo 0x60ab10` on 2026-12-10 lists one unconditional call, at `005fe1bb`,
which Ghidra leaves outside a function.

Every case runs game.exe's own code with the four callees hooked; no callee is
simulated. The release hook answers a value the case carries, so the model has
to carry it into `EAX`. The observables are the ordered calls with their words,
the seven registers, `ESP`, the record and the two link blocks, the 0x20 bytes
below the entry `ESP` and the 0x10 bytes at it. `--mutation-check` plants one
defect at a time in the model and requires each of them to be caught. Checks
game.exe only.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_EBP,
                               UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EDI,
                               UC_X86_REG_ESI, UC_X86_REG_EIP, UC_X86_REG_ESP)

import emu

FUNC = 0x60AB10
NAME = "gfx_pair_unlink"
RECORD = emu.HEAP + 0x10000                 # the record the case names
NODE_A = emu.HEAP + 0x20000                 # a stand-in for the +0x28 link
NODE_B = emu.HEAP + 0x30000                 # a stand-in for the +0x2c link
BLOCK_SIZE = 0x30                           # the words read reach +0x2c
LINK_A = 0x28                               # the record's first link
LINK_B = 0x2C                               # the record's second link
LINE = 0x141                                # the line the error path pushes
RELEASE = 0x60A9D0                          # the GfxHash.cpp routine
ADDRESS_CALL = 0x408090                     # FUN_00408090, hands back its call site
REPORT = 0x408A60                           # FUN_00408a60, the diagnostic
TEXT = 0x6CC837                             # DAT_006cc837, the empty file name
OTHER_TEXT = emu.HEAP + 0x80000             # a stand-in the model can claim instead
FATAL_EXIT = 0x681E09                       # FUN_00681e09, exit(-1)
ADDRESS_RETURN = 0x60AB24                   # the address FUN_00408090 hands back
REPORT_RETURN = 0x60AB2F                    # the address the diagnostic CALL left
EXIT_RETURN = 0x60AB39                      # the address the exit CALL left
RELEASE_RETURN = 0x60AB5E                   # the address the release CALL left
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
STOCK = bytes.fromhex("558bec"             # PUSH EBP, MOV EBP,ESP
                      "8b4508"             # MOV EAX,[EBP+0x8]
                      "85c0"               # TEST EAX,EAX
                      "751f"               # JNZ 0x60ab39
                      "6841010000"         # PUSH 0x141
                      "e86cd5dfff"         # CALL FUN_00408090
                      "50"                 # PUSH EAX
                      "6837c86c00"         # PUSH 0x6cc837
                      "e831dfdfff"         # CALL FUN_00408a60
                      "83c40c"             # ADD ESP,0xc
                      "6aff"               # PUSH -0x1
                      "e8d0720700"         # CALL FUN_00681e09
                      "56"                 # PUSH ESI
                      "8b7028"             # MOV ESI,[EAX+0x28]
                      "85f6"               # TEST ESI,ESI
                      "57"                 # PUSH EDI
                      "7406"               # JZ 0x60ab48
                      "8b782c"             # MOV EDI,[EAX+0x2c]
                      "897e2c"             # MOV [ESI+0x2c],EDI
                      "8b702c"             # MOV ESI,[EAX+0x2c]
                      "85f6"               # TEST ESI,ESI
                      "7406"               # JZ 0x60ab55
                      "8b7828"             # MOV EDI,[EAX+0x28]
                      "897e28"             # MOV [ESI+0x28],EDI
                      "50"                 # PUSH EAX
                      "51"                 # PUSH ECX
                      "8bca"               # MOV ECX,EDX
                      "e872feffff"         # CALL FUN_0060a9d0
                      "5f"                 # POP EDI
                      "5e"                 # POP ESI
                      "5d"                 # POP EBP
                      "c20400")            # RET 0x4
assert len(STOCK) == 0x60AB64 - FUNC, f"STOCK is {len(STOCK)} bytes"
MASK = 0xFFFFFFFF
CALL_LIMIT = 20000
STACK_WINDOW = 0x20
ENTRY_WINDOW = 0x10
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 8                     # the return word plus one word
ENTRY_EBP = ENTRY_ESP - 4                   # PUSH EBP; MOV EBP,ESP
ESP_AFTER_RET = ENTRY_ESP + 8               # RET 0x4 pops the return and one
ARG_RECORD = 4                              # ENTRY_ESP + 0x4, the record
ARG_OFFSET_A = 0x28                         # the record's first link slot
ARG_OFFSET_B = 0x2C                         # the record's second link slot
SAVED_EBP = 0x1C                            # ENTRY_ESP - 0x4, in window
LINE_WORD = 0x18                            # ENTRY_ESP - 0x8, the PUSH 0x141
SAVED_ESI = 0x18                            # ENTRY_ESP - 0x8, the incoming ESI
EXIT_RET = 0x14                             # ENTRY_ESP - 0xc, the exit CALL's word
SAVED_EDI = 0x14                            # ENTRY_ESP - 0xc, the incoming EDI
TEXT_WORD = 0x10                            # ENTRY_ESP - 0x10, the file name
RECORD_WORD = 0x10                          # ENTRY_ESP - 0x10, the PUSH EAX
REPORT_RET = 0x0C                           # ENTRY_ESP - 0x14, the diagnostic's word
ECX_WORD = 0x0C                             # ENTRY_ESP - 0x14, the PUSH ECX
RELEASE_RET = 0x08                          # ENTRY_ESP - 0x18, the release CALL's word
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")
ENTRY_REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")


class Fatal(Exception):
    """Raised inside the FUN_00681e09 hook, which the real code does not pass."""


def pattern(size, seed):
    """A block with no zero byte in it, so a written 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return (value & MASK).to_bytes(4, "little")


def incoming_of(case):
    """The registers the entry sees; ECX and EDX are both live here."""
    (_, _, _, _, _, seed) = case
    low = seed & 0xFFFF
    return {"eax": 0x1A000000 + low, "ebx": 0x2B000000 + low,
            "ecx": 0x0C0C0000 + low, "edx": 0x0D0D0000 + low,
            "esi": 0x5E000000 + low, "edi": 0x6F000000 + low,
            "ebp": 0x2A2A0000 + low}


def answers_of(case):
    """The value the GfxHash.cpp routine hands back."""
    (_, _, _, _, _, seed) = case
    rng = random.Random(seed * 0x9E3779B1 ^ 0x60AB10)
    return {"release": rng.getrandbits(31) | 0x40000000}


def text_of(mutation):
    return OTHER_TEXT if mutation == "text_is_not_empty" else TEXT


def runs_of(case, mutation):
    """Whether the record word is null, which runs the error path."""
    record = case[0]
    if mutation == "record_check_missing":
        return False
    if mutation == "record_check_is_reversed":
        return record != 0
    return record == 0


def links_of(case, mutation):
    """The two link words the record carries."""
    (_, link_a, link_b, _, _, _) = case
    if mutation == "link_a_is_null":
        link_a = 0
    if mutation == "link_b_is_null":
        link_b = 0
    return link_a, link_b


def below_of(case, mutation):
    """The 0x20 bytes below the entry ESP: the saved registers, the words the
    error path pushes and the two words the release call is given."""
    (_, _, _, _, _, seed) = case
    incoming = incoming_of(case)
    below = bytearray(pattern(STACK_WINDOW, seed))
    record = case[0]
    if runs_of(case, mutation):
        if mutation != "saved_ebp_missing":
            below[SAVED_EBP:SAVED_EBP + 4] = dword(incoming["ebp"])
        if mutation != "exit_return_missing":
            below[EXIT_RET:EXIT_RET + 4] = dword(EXIT_RETURN)
        if mutation != "text_word_missing":
            below[TEXT_WORD:TEXT_WORD + 4] = dword(text_of(mutation))
        if mutation != "report_return_missing":
            below[REPORT_RET:REPORT_RET + 4] = dword(REPORT_RETURN)
        word = 0 if mutation == "exit_word_is_not_minus_one" else MASK
        if mutation != "exit_word_missing":
            below[LINE_WORD:LINE_WORD + 4] = dword(word)
    else:
        if mutation != "saved_ebp_missing":
            below[SAVED_EBP:SAVED_EBP + 4] = dword(incoming["ebp"])
        if mutation != "saved_esi_missing":
            below[SAVED_ESI:SAVED_ESI + 4] = dword(incoming["esi"])
        if mutation != "saved_edi_missing":
            below[SAVED_EDI:SAVED_EDI + 4] = dword(incoming["edi"])
        if mutation != "release_return_missing":
            below[RELEASE_RET:RELEASE_RET + 4] = dword(RELEASE_RETURN)
        if mutation != "record_word_missing":
            below[RECORD_WORD:RECORD_WORD + 4] = dword(record)
        if mutation != "ecx_word_missing":
            below[ECX_WORD:ECX_WORD + 4] = dword(incoming["ecx"])
    return bytes(below)


def above_of(case, mutation):
    """The 0x10 bytes at the entry ESP: the return word and the record word."""
    (_, _, _, _, _, seed) = case
    above = bytearray(pattern(ENTRY_WINDOW, seed))
    if mutation == "return_word_written":
        above[0:4] = dword(0)
    else:
        above[0:4] = dword(emu.RET_MAGIC)
    above[ARG_RECORD:ARG_RECORD + 4] = dword(case[0])
    if mutation == "above_word_written":
        above[ENTRY_WINDOW - 4:ENTRY_WINDOW] = dword(0)
    return bytes(above)


def block_of(seed):
    """A 0x30-byte block seeded with a pattern that holds no zero byte."""
    return bytearray(pattern(BLOCK_SIZE, seed))


def put(block, offset, value):
    """Fold one dword into a model block."""
    block[offset:offset + 4] = dword(value)
    return bytes(block)


def record_block_of(case, mutation):
    """The record: the two link words the case carries and nothing else."""
    (_, link_a, link_b, _, _, seed) = case
    block = block_of(seed)
    put(block, ARG_OFFSET_A, link_a)
    put(block, ARG_OFFSET_B, link_b)
    out = bytes(block)
    if mutation == "record_written":
        out = b"\x00" * 4 + out[4:]
    return out


def node_a_block_of(case, mutation):
    """The block the first link names: its +0x2c takes the second link."""
    (_, link_a, link_b, _, _, seed) = case
    block = block_of(seed)
    if case[0] and link_a:
        skip = mutation in ("link_a_write_missing", "link_a_check_is_reversed")
        if not skip:
            offset = ARG_OFFSET_A if mutation == "link_a_offset_is_0x28" \
                else ARG_OFFSET_B
            value = link_a if mutation == "link_a_target_is_a" else link_b
            block = put(block, offset, value)
    return bytes(block)


def node_b_block_of(case, mutation):
    """The block the second link names: its +0x28 takes the first link."""
    (_, link_a, link_b, _, _, seed) = case
    block = block_of(seed)
    if case[0] and link_b:
        skip = mutation in ("link_b_write_missing", "link_b_check_is_reversed")
        if not skip:
            offset = ARG_OFFSET_B if mutation == "link_b_offset_is_0x2c" \
                else ARG_OFFSET_A
            value = link_b if mutation == "link_b_target_is_b" else link_a
            block = put(block, offset, value)
    return bytes(block)


def model(case, answers, mutation=None):
    """What the entry should leave: the calls, the registers, `ESP`, the three
    memory blocks and the two stack windows."""
    (_, _, _, _, _, _) = case
    incoming = incoming_of(case)
    registers = dict(incoming)
    record = case[0]
    calls = []
    if runs_of(case, mutation):
        registers["eax"] = 0                # the diagnostic answers 0, then the exit
        registers["ebp"] = ENTRY_EBP        # MOV EBP,ESP and the path has no POP
        if mutation != "address_call_missing":
            calls.append(("address", (ADDRESS_RETURN,)))
        if mutation != "report_call_missing":
            line = LINE + 1 if mutation == "line_is_plus_one" else LINE
            if mutation == "line_is_not_0x141":
                line = 0x160
            calls.append(("report", (text_of(mutation), ADDRESS_RETURN, line)))
        if mutation != "exit_call_missing":
            word = 0 if mutation == "exit_word_is_not_minus_one" else MASK
            calls.append(("exit", (word,)))
        if mutation == "error_path_esi_clobbered":
            registers["esi"] = 0
        if mutation == "error_path_edi_clobbered":
            registers["edi"] = 0
        esp = ENTRY_ESP - 0xC
        ended = "exit"
    else:
        if mutation != "release_call_missing":
            ecx = incoming["edx"]
            if mutation == "call_ecx_is_not_edx":
                ecx = incoming["ecx"]
            first, second = incoming["ecx"], record
            if mutation == "call_words_swapped":
                first, second = second, first
            calls.append(("release", (ecx, first, second)))
        registers["eax"] = answers["release"]
        if mutation == "eax_is_zero":
            registers["eax"] = 0
        registers["ecx"] = incoming["edx"]
        if mutation == "ecx_clobbered":
            registers["ecx"] = 0
        if mutation == "edx_clobbered":
            registers["edx"] = 0
        if mutation == "esi_clobbered":
            registers["esi"] = 0
        if mutation == "edi_clobbered":
            registers["edi"] = 0
        if mutation == "ebp_clobbered":
            registers["ebp"] = 0
        if mutation == "ebx_clobbered":
            registers["ebx"] = 0
        esp = ENTRY_ESP if mutation == "esp_is_not_after_ret" else ESP_AFTER_RET
        ended = "return"
    return {"calls": tuple(calls), "ended": ended, "registers": registers,
            "esp": esp, "record": record_block_of(case, mutation),
            "node_a": node_a_block_of(case, mutation),
            "node_b": node_b_block_of(case, mutation),
            "below": below_of(case, mutation), "above": above_of(case, mutation)}


def fixed_cases():
    """Five shapes: both links, one link, none, and a null record."""
    return [(RECORD, NODE_A, NODE_B, 0x31, 0x32, 1),
            (RECORD, 0, NODE_B, 0x41, 0x42, 2),
            (RECORD, NODE_A, 0, 0x51, 0x52, 3),
            (RECORD, 0, 0, 0x61, 0x62, 4),
            (0, NODE_A, NODE_B, 0x71, 0x72, 5)]


def random_case(rng):
    """The record word, the two link words, ECX, EDX and the seed."""
    return (rng.choice((RECORD, RECORD, RECORD, 0)),
            rng.choice((NODE_A, NODE_A, 0)), rng.choice((NODE_B, NODE_B, 0)),
            rng.getrandbits(32), rng.getrandbits(32), rng.getrandbits(24))


MUTATIONS = ("record_check_missing", "record_check_is_reversed",
             "line_is_not_0x141", "line_is_plus_one", "text_is_not_empty",
             "exit_word_is_not_minus_one", "exit_word_missing",
             "address_call_missing", "report_call_missing", "exit_call_missing",
             "exit_return_missing", "report_return_missing", "text_word_missing",
             "link_a_write_missing", "link_b_write_missing",
             "link_a_target_is_a", "link_b_target_is_b",
             "link_a_offset_is_0x28", "link_b_offset_is_0x2c",
             "link_a_check_is_reversed", "link_b_check_is_reversed",
             "record_written", "release_call_missing", "call_words_swapped",
             "call_ecx_is_not_edx", "record_word_missing", "ecx_word_missing",
             "release_return_missing", "saved_esi_missing", "saved_edi_missing",
             "saved_ebp_missing", "eax_is_zero", "ecx_clobbered",
             "edx_clobbered", "esi_clobbered", "edi_clobbered", "ebp_clobbered",
             "ebx_clobbered", "error_path_esi_clobbered",
             "error_path_edi_clobbered", "esp_is_not_after_ret",
             "above_word_written", "return_word_written")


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
    """One emulator running the entry with the four callees hooked and the
    record and the two link blocks the case seeds."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        if bytes(machine.read(FUNC, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} does not carry the {len(STOCK)} body "
                             f"bytes the oracle rebuilds")
        self.calls = []
        self.exit_esp = 0
        self.answers = {}
        machine.hook(RELEASE, self.on_release, 2)
        machine.hook(ADDRESS_CALL, self.on_address, 0)
        machine.hook(REPORT, self.on_report, 0)
        machine.hook(FATAL_EXIT, self.on_exit, 0)

    def on_release(self, current):
        """FUN_0060a9d0: ECX the incoming EDX and two words."""
        self.calls.append(("release", (
            current.mu.reg_read(UC_X86_REG_ECX),
            current.arg(0), current.arg(1))))
        return self.answers["release"]

    def on_address(self, current):
        """FUN_00408090: four bytes that hand back the address their CALL left."""
        site = current.r32(current.mu.reg_read(UC_X86_REG_ESP))
        self.calls.append(("address", (site,)))
        return site

    def on_report(self, current):
        """FUN_00408a60: the file name, the call site and the line, and 0."""
        self.calls.append(("report", tuple(current.arg(index)
                                           for index in range(3))))
        return 0

    def on_exit(self, current):
        """FUN_00681e09: the fatal exit, which the real code does not pass."""
        self.exit_esp = current.mu.reg_read(UC_X86_REG_ESP)
        self.calls.append(("exit", (current.arg(0),)))
        raise Fatal(current.arg(0))

    def run(self, case):
        """(the record word, the two link words, ECX, EDX, the seed)."""
        machine = self.machine
        mu = machine.mu
        incoming = incoming_of(case)
        self.calls = []
        self.exit_esp = 0
        self.answers = answers_of(case)
        (_, link_a, link_b, _, _, seed) = case
        mu.mem_write(RECORD, pattern(BLOCK_SIZE, seed))
        mu.mem_write(NODE_A, pattern(BLOCK_SIZE, seed))
        mu.mem_write(NODE_B, pattern(BLOCK_SIZE, seed))
        mu.mem_write(RECORD + ARG_OFFSET_A, dword(link_a))
        mu.mem_write(RECORD + ARG_OFFSET_B, dword(link_b))
        mu.mem_write(ENTRY_ESP - STACK_WINDOW, pattern(STACK_WINDOW, seed))
        mu.mem_write(ENTRY_ESP, pattern(ENTRY_WINDOW, seed))
        ended = "return"
        try:
            machine.call(FUNC, case[0], limit=CALL_LIMIT,
                         ecx=incoming["ecx"], edx=incoming["edx"],
                         regs=dict((name, incoming[name])
                                   for name in ENTRY_REGISTERS))
        except Fatal:
            ended = "exit"
        return {"calls": tuple(self.calls), "ended": ended,
                "registers": dict((name, mu.reg_read(REGISTER[name]))
                                  for name in REGISTERS),
                "esp": (self.exit_esp if ended == "exit" else
                        mu.reg_read(UC_X86_REG_ESP)),
                "record": bytes(mu.mem_read(RECORD, BLOCK_SIZE)),
                "node_a": bytes(mu.mem_read(NODE_A, BLOCK_SIZE)),
                "node_b": bytes(mu.mem_read(NODE_B, BLOCK_SIZE)),
                "below": bytes(mu.mem_read(ENTRY_ESP - STACK_WINDOW,
                                           STACK_WINDOW)),
                "above": bytes(mu.mem_read(ENTRY_ESP, ENTRY_WINDOW))}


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
        want = model(case, rig.answers, mutation)
        for key in want:
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} record=0x{case[0]:08x} "
                        f"{key}: {describe(key, got[key], want[key])}")
        eip = rig.machine.mu.reg_read(UC_X86_REG_EIP)
        if got["ended"] != "exit" and eip != emu.RET_MAGIC:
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
    raise SystemExit(main())