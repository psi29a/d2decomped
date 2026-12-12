# SPDX-License-Identifier: GPL-3.0-or-later
"""The 0x60fbe0 ignore list entry drop of game.exe 1.14d, against a model
transcribed from its disassembly.

Run: cd tools/emu && .venv/bin/python ignorelist_entry_drop.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0060fbe0

`FUN_0060fbe0` (90 bytes, 0x60fbe0..0x60fc39) is fastcall with an object in
`ECX` and a name in the stack word, and answers 0 or 1.

    0060fbe0  PUSH EBP
    0060fbe1  MOV EBP,ESP
    0060fbe3  PUSH EBX
    0060fbe4  MOV EBX,dword ptr [EBP + 0x8]   ; the name
    0060fbe7  TEST EBX,EBX
    0060fbe9  PUSH EDI
    0060fbea  MOV EDI,ECX                    ; the object
    0060fbec  JZ 0x0060fc32
    0060fbee  CMP byte ptr [EBX],0x0
    0060fbf1  JZ 0x0060fc32
    0060fbf3  MOV EAX,dword ptr [EDI]        ; the vtable
    0060fbf5  MOV EDX,dword ptr [EAX + 0x20] ; virtual slot 8
    0060fbf8  CALL EDX                       ; no words, ECX the object
    0060fbfa  TEST EAX,EAX
    0060fbfc  JZ 0x0060fc32
    0060fbfe  PUSH ESI
    0060fbff  LEA ESI,[EDI + 0x2c]           ; the list
    0060fc02  PUSH EBX                       ; the name
    0060fc03  MOV ECX,ESI
    0060fc05  CALL 0x0060f8b0                ; ignorelist_find
    0060fc0a  TEST EAX,EAX
    0060fc0c  JZ 0x0060fc29
    0060fc0e  PUSH EAX                       ; the node
    0060fc0f  MOV ECX,ESI
    0060fc11  CALL 0x0060e6e0
    0060fc16  MOV ECX,EDI
    0060fc18  CALL 0x0060f0a0
    0060fc1d  POP ESI
    0060fc1e  POP EDI
    0060fc1f  MOV EAX,0x1
    0060fc24  POP EBX
    0060fc25  POP EBP
    0060fc26  RET 0x4
    0060fc29  POP ESI
    0060fc2a  POP EDI
    0060fc2b  XOR EAX,EAX
    0060fc2d  POP EBX
    0060fc2e  POP EBP
    0060fc2f  RET 0x4
    0060fc32  POP EDI
    0060fc33  XOR EAX,EAX
    0060fc35  POP EBX
    0060fc36  POP EBP
    0060fc37  RET 0x4

The shape matches `ignorelist_text_test` (`FUN_0060fd50`, unnamed-frontier.md):
a null name, an empty name or a zero virtual slot 8 answer gives 0, and
otherwise `ignorelist_find` (`FUN_0060f8b0`) runs on a list. This entry takes
its list at `+0x2c` and, when the find answers a node, runs `FUN_0060e6e0` —
the removal `stpl_list_delete_node` (`FUN_0060e7a0`) calls before its virtual
slot 0 — on the list with the node, then `FUN_0060f0a0` on the object, and
answers 1. `XrefsTo 0x60fbe0` on 2026-12-10 lists one data reference,
`006e62ec -> 0060fbe0 [DATA]`.

The virtual call goes to a stub slot the rig registers, so the oracle records
the object it is handed. The emu stub touches only `EAX`, `ESP` and `EIP`, so
`ECX` and `EDX` keep the values the entry set for them across each hooked
call. The observables are the ordered calls with their words, the seven
registers, `ESP`, the object, the vtable, the name and the node, the 0x20
bytes below the entry `ESP` and the 0x10 bytes at it. `--mutation-check`
plants one defect at a time in the model and requires each of them to be
caught. Checks game.exe only.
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

FUNC = 0x60FBE0
NAME = "ignorelist_entry_drop"
OBJECT = emu.HEAP + 0x10000                 # the object the case names
OBJECT_SIZE = 0x40                          # the words read and the list at +0x2c
VTABLE = emu.HEAP + 0x20000                 # a stand-in for the object's vtable
VTABLE_SIZE = 0x30                          # slot 8 at +0x20
NAME_BUF = emu.HEAP + 0x30000               # a stand-in for the name string
NAME_SIZE = 0x20
NODE = emu.HEAP + 0x40000                   # a stand-in for the node found
NODE_SIZE = 0x10
LIST = 0x2C                                 # the object's list slot
SLOT = 0x20                                 # virtual slot 8 in the vtable
FIND = 0x60F8B0                             # ignorelist_find, one word
NODE_DROP = 0x60E6E0                        # the removal, one word
FOLLOW_UP = 0x60F0A0                        # the object's follow-up, no words
VIRTUAL_RETURN = 0x60FBFA                   # the address the CALL EDX left
FIND_RETURN = 0x60FC0A                      # the address the find CALL left
DROP_RETURN = 0x60FC16                      # the address the removal CALL left
FOLLOW_RETURN = 0x60FC1D                    # the address the follow-up CALL left
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
STOCK = bytes.fromhex("558bec"             # PUSH EBP, MOV EBP,ESP
                      "53"                 # PUSH EBX
                      "8b5d08"             # MOV EBX,[EBP+0x8]
                      "85db"               # TEST EBX,EBX
                      "57"                 # PUSH EDI
                      "8bf9"               # MOV EDI,ECX
                      "7444"               # JZ 0x60fc32
                      "803b00"             # CMP byte ptr [EBX],0x0
                      "743f"               # JZ 0x60fc32
                      "8b07"               # MOV EAX,[EDI]
                      "8b5020"             # MOV EDX,[EAX+0x20]
                      "ffd2"               # CALL EDX
                      "85c0"               # TEST EAX,EAX
                      "7434"               # JZ 0x60fc32
                      "56"                 # PUSH ESI
                      "8d772c"             # LEA ESI,[EDI+0x2c]
                      "53"                 # PUSH EBX
                      "8bce"               # MOV ECX,ESI
                      "e8a6fcffff"         # CALL 0x60f8b0
                      "85c0"               # TEST EAX,EAX
                      "741b"               # JZ 0x60fc29
                      "50"                 # PUSH EAX
                      "8bce"               # MOV ECX,ESI
                      "e8caeaffff"         # CALL 0x60e6e0
                      "8bcf"               # MOV ECX,EDI
                      "e883f4ffff"         # CALL 0x60f0a0
                      "5e"                 # POP ESI
                      "5f"                 # POP EDI
                      "b801000000"         # MOV EAX,0x1
                      "5b"                 # POP EBX
                      "5d"                 # POP EBP
                      "c20400"             # RET 0x4
                      "5e"                 # POP ESI
                      "5f"                 # POP EDI
                      "33c0"               # XOR EAX,EAX
                      "5b"                 # POP EBX
                      "5d"                 # POP EBP
                      "c20400"             # RET 0x4
                      "5f"                 # POP EDI
                      "33c0"               # XOR EAX,EAX
                      "5b"                 # POP EBX
                      "5d"                 # POP EBP
                      "c20400")            # RET 0x4
assert len(STOCK) == 0x60FC3A - FUNC, f"STOCK is {len(STOCK)} bytes"
MASK = 0xFFFFFFFF
CALL_LIMIT = 20000
STACK_WINDOW = 0x20
ENTRY_WINDOW = 0x10
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 8                     # the return word plus one word
ESP_AFTER_RET = ENTRY_ESP + 8               # RET 0x4 pops the return and one
ARG_NAME = 4                                # ENTRY_ESP + 0x4, the name word
SAVED_EBP = 0x1C                            # ENTRY_ESP - 0x4, in window
SAVED_EBX = 0x18                            # ENTRY_ESP - 0x8, in window
SAVED_EDI = 0x14                            # ENTRY_ESP - 0xc, in window
SAVED_ESI = 0x10                            # ENTRY_ESP - 0x10, in window
NAME_WORD = 0x0C                            # ENTRY_ESP - 0x14, the PUSH EBX
NODE_WORD = 0x0C                            # ENTRY_ESP - 0x14, the PUSH EAX
FOLLOW_WORD = 0x0C                          # ENTRY_ESP - 0x14, the CALL's word
FIND_RET = 0x08                             # ENTRY_ESP - 0x18, the find CALL's word
DROP_RET = 0x08                             # ENTRY_ESP - 0x18, the removal's word
VIRTUAL_RETURN_WORD = 0x10                  # ENTRY_ESP - 0x10, the CALL EDX word
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")


def pattern(size, seed):
    """A block with no zero byte in it, so a written 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return (value & MASK).to_bytes(4, "little")


def incoming_of(case):
    """The registers the entry sees; ECX the object."""
    (_, _, _, _, seed) = case
    low = seed & 0xFFFF
    return {"eax": 0x1A000000 + low, "ebx": 0x2B000000 + low,
            "ecx": OBJECT, "edx": 0x0D0D0000 + low,
            "esi": 0x5E000000 + low, "edi": 0x6F000000 + low,
            "ebp": 0x2A2A0000 + low}


def answers_of(case):
    """What the virtual slot and the find hand back."""
    return {"virtual": case[2], "find": case[3]}


def path_of(case, mutation):
    """Which of the four routes the entry takes: early, virtual_zero,
    not_found or found."""
    (name, empty, _, _, _) = case
    if mutation == "name_check_missing":
        return "virtual_zero" if not name else path_of(case, None)
    if mutation == "empty_check_missing":
        if name and empty:                     # the skipped guard: go on to the virtual call
            return "virtual_zero" if not case[2] else ("found" if case[3] else "not_found")
        return path_of(case, None)
    if mutation == "virtual_check_missing":
        if name and not empty and not case[2]:  # a zero answer falls through to the find
            return "found" if case[3] else "not_found"
        return path_of(case, None)
    if mutation == "found_check_is_reversed":
        return "found"
    if not name or empty:
        return "early"
    if not case[2]:
        return "virtual_zero"
    return "found" if case[3] else "not_found"


def below_of(case, mutation):
    """The 0x20 bytes below the entry ESP: the saved registers and the words
    each route leaves."""
    (_, _, _, _, seed) = case
    incoming = incoming_of(case)
    below = bytearray(pattern(STACK_WINDOW, seed))
    route = path_of(case, mutation)
    if route == "virtual_zero":
        if mutation != "virtual_return_missing":
            below[VIRTUAL_RETURN_WORD:VIRTUAL_RETURN_WORD + 4] = \
                dword(VIRTUAL_RETURN)
    elif route != "early":
        if mutation != "saved_esi_missing":
            below[SAVED_ESI:SAVED_ESI + 4] = dword(incoming["esi"])
    if route == "found":
        if mutation != "follow_word_missing":
            below[FOLLOW_WORD:FOLLOW_WORD + 4] = dword(FOLLOW_RETURN)
        if mutation != "drop_return_missing":
            below[DROP_RET:DROP_RET + 4] = dword(DROP_RETURN)
    elif route == "not_found":
        if mutation != "name_word_missing":
            below[NAME_WORD:NAME_WORD + 4] = dword(case[0])
        if mutation != "find_return_missing":
            below[FIND_RET:FIND_RET + 4] = dword(FIND_RETURN)
    if mutation != "saved_ebp_missing":
        below[SAVED_EBP:SAVED_EBP + 4] = dword(incoming["ebp"])
    if mutation != "saved_ebx_missing":
        below[SAVED_EBX:SAVED_EBX + 4] = dword(incoming["ebx"])
    if mutation != "saved_edi_missing":
        below[SAVED_EDI:SAVED_EDI + 4] = dword(incoming["edi"])
    return bytes(below)


def above_of(case, mutation):
    """The 0x10 bytes at the entry ESP: the return word and the name word."""
    (_, _, _, _, seed) = case
    above = bytearray(pattern(ENTRY_WINDOW, seed))
    if mutation == "return_word_written":
        above[0:4] = dword(0)
    else:
        above[0:4] = dword(emu.RET_MAGIC)
    above[ARG_NAME:ARG_NAME + 4] = dword(case[0])
    if mutation == "above_word_written":
        above[ENTRY_WINDOW - 4:ENTRY_WINDOW] = dword(0)
    return bytes(above)


def put(block, offset, value):
    out = bytearray(block)
    out[offset:offset + 4] = dword(value)
    return bytes(out)


def model(case, answers, mutation=None):
    """What the entry should leave: the calls, the registers, `ESP`, the four
    memory blocks and the two stack windows."""
    (_, _, _, _, _) = case
    incoming = incoming_of(case)
    registers = dict(incoming)
    name = case[0]
    route = path_of(case, mutation)
    calls = []
    if route == "early":
        registers["eax"] = 0
        esp = ESP_AFTER_RET
    elif route == "virtual_zero":
        if mutation != "virtual_call_missing":
            calls.append(("virtual", (incoming["ecx"],)))
        registers["eax"] = 0
        if mutation != "virtual_call_missing":
            registers["edx"] = VIRTUAL_SLOT
        esp = ESP_AFTER_RET
    elif route == "not_found":
        if mutation != "virtual_call_missing":
            calls.append(("virtual", (incoming["ecx"],)))
        if mutation != "find_call_missing":
            calls.append(("find", (OBJECT + LIST, name)))
        registers["eax"] = 0
        registers["edx"] = VIRTUAL_SLOT
        registers["ecx"] = OBJECT + LIST
        esp = ESP_AFTER_RET
    else:
        node = answers["find"]
        if mutation != "virtual_call_missing":
            calls.append(("virtual", (incoming["ecx"],)))
        if mutation != "find_call_missing":
            calls.append(("find", (OBJECT + LIST, name)))
        if mutation != "drop_call_missing":
            calls.append(("drop", (OBJECT + LIST, node)))
        if mutation != "follow_call_missing":
            calls.append(("follow", (incoming["ecx"],)))
        registers["eax"] = 1
        if mutation == "answer_is_not_one":
            registers["eax"] = 0
        registers["edx"] = VIRTUAL_SLOT
        registers["ecx"] = incoming["ecx"]
        if mutation == "esi_clobbered":
            registers["esi"] = 0
        esp = ESP_AFTER_RET
    if mutation == "eax_is_not_answered":
        registers["eax"] = 0
    if mutation == "ebx_clobbered":
        registers["ebx"] = 0
    if mutation == "ecx_clobbered":
        registers["ecx"] = 0
    if mutation == "edx_clobbered":
        registers["edx"] = 0
    if mutation == "edi_clobbered":
        registers["edi"] = 0
    if mutation == "ebp_clobbered":
        registers["ebp"] = 0
    if mutation == "esp_is_not_after_ret":
        esp = ENTRY_ESP
    return {"calls": tuple(calls), "ended": "return", "registers": registers,
            "esp": esp, "object": object_of(case, mutation),
            "vtable": vtable_of(case, mutation), "name": name_of(case, mutation),
            "node": node_of(case, mutation), "below": below_of(case, mutation),
            "above": above_of(case, mutation)}


VIRTUAL_SLOT = emu.STUB + 16 * 400          # the slot the rig registers


def object_of(case, mutation):
    """The object: the vtable pointer and the list slot the case carries."""
    (_, _, _, _, seed) = case
    block = bytearray(pattern(OBJECT_SIZE, seed))
    block[0:4] = dword(VTABLE)
    block[LIST:LIST + 4] = dword(NODE)
    out = bytes(block)
    if mutation == "object_written":
        out = b"\x00" * 4 + out[4:]
    return out


def vtable_of(case, mutation):
    """The vtable: slot 8 holds the address the rig registers."""
    (_, _, _, _, seed) = case
    block = bytearray(pattern(VTABLE_SIZE, seed))
    block[SLOT:SLOT + 4] = dword(VIRTUAL_SLOT)
    out = bytes(block)
    if mutation == "vtable_written":
        out = b"\x00" * 4 + out[4:]
    return out


def name_of(case, mutation):
    """The name: empty when the case says so, a pattern otherwise."""
    (name, empty, _, _, seed) = case
    if not name:
        return pattern(NAME_SIZE, seed)
    if empty:
        return b"\x00" * NAME_SIZE
    out = pattern(NAME_SIZE, seed)
    if mutation == "name_written":
        out = b"\x00" * 4 + out[4:]
    return out


def node_of(case, mutation):
    """The node the find answers, which the entry only hands on."""
    (_, _, _, _, seed) = case
    out = pattern(NODE_SIZE, seed)
    if mutation == "node_written":
        out = b"\x00" * 4 + out[4:]
    return out


MUTATIONS = ("name_check_missing", "empty_check_missing",
             "virtual_check_missing", "found_check_is_reversed",
             "virtual_call_missing", "find_call_missing", "drop_call_missing",
             "follow_call_missing", "name_word_missing", "find_return_missing",
             "drop_return_missing", "follow_word_missing",
             "virtual_return_missing", "saved_esi_missing",
             "saved_ebx_missing", "saved_edi_missing", "saved_ebp_missing",
             "object_written", "vtable_written", "name_written",
             "node_written", "answer_is_not_one", "eax_is_not_answered",
             "ebx_clobbered", "ecx_clobbered", "edx_clobbered", "esi_clobbered",
             "edi_clobbered", "ebp_clobbered", "esp_is_not_after_ret",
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
    """One emulator running the entry with the three direct callees hooked, the
    virtual slot 8 call on a stub slot of its own and the four memory blocks
    the case seeds."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        if bytes(machine.read(FUNC, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} does not carry the {len(STOCK)} body "
                             f"bytes the oracle rebuilds")
        self.calls = []
        self.answers = {}
        machine.hook(FIND, self.on_find, 1)
        machine.hook(NODE_DROP, self.on_drop, 1)
        machine.hook(FOLLOW_UP, self.on_follow, 0)
        machine.slots[VIRTUAL_SLOT] = ("vtable_call", self.on_virtual)

    def on_virtual(self, current):
        """Virtual slot 8: ECX the object and no words."""
        self.calls.append(("virtual", (current.mu.reg_read(UC_X86_REG_ECX),)))
        return (self.answers["virtual"], 0)

    def on_find(self, current):
        """FUN_0060f8b0: ECX the list and the name."""
        self.calls.append(("find", (current.mu.reg_read(UC_X86_REG_ECX),
                                    current.arg(0))))
        return self.answers["find"]

    def on_drop(self, current):
        """FUN_0060e6e0: ECX the list and the node."""
        self.calls.append(("drop", (current.mu.reg_read(UC_X86_REG_ECX),
                                    current.arg(0))))
        return 0

    def on_follow(self, current):
        """FUN_0060f0a0: ECX the object and no words."""
        self.calls.append(("follow", (current.mu.reg_read(UC_X86_REG_ECX),)))
        return 0

    def run(self, case):
        """(the name word, the empty flag, the virtual answer, the find
        answer and the seed)."""
        machine = self.machine
        mu = machine.mu
        incoming = incoming_of(case)
        self.calls = []
        self.answers = answers_of(case)
        (_, _, _, _, seed) = case
        mu.mem_write(OBJECT, object_of(case, None))
        mu.mem_write(VTABLE, vtable_of(case, None))
        mu.mem_write(NAME_BUF, name_of(case, None))
        mu.mem_write(NODE, pattern(NODE_SIZE, seed))
        mu.mem_write(ENTRY_ESP - STACK_WINDOW, pattern(STACK_WINDOW, seed))
        mu.mem_write(ENTRY_ESP, pattern(ENTRY_WINDOW, seed))
        machine.call(FUNC, case[0], limit=CALL_LIMIT, ecx=incoming["ecx"],
                     edx=incoming["edx"],
                     regs=dict((name, incoming[name])
                               for name in REGISTERS))
        return {"calls": tuple(self.calls), "ended": "return",
                "registers": dict((name, mu.reg_read(REGISTER[name]))
                                  for name in REGISTERS),
                "esp": mu.reg_read(UC_X86_REG_ESP),
                "object": bytes(mu.mem_read(OBJECT, OBJECT_SIZE)),
                "vtable": bytes(mu.mem_read(VTABLE, VTABLE_SIZE)),
                "name": bytes(mu.mem_read(NAME_BUF, NAME_SIZE)),
                "node": bytes(mu.mem_read(NODE, NODE_SIZE)),
                "below": bytes(mu.mem_read(ENTRY_ESP - STACK_WINDOW,
                                           STACK_WINDOW)),
                "above": bytes(mu.mem_read(ENTRY_ESP, ENTRY_WINDOW))}


REGISTER = {"eax": UC_X86_REG_EAX, "ebx": UC_X86_REG_EBX, "ecx": UC_X86_REG_ECX,
            "edx": UC_X86_REG_EDX, "esi": UC_X86_REG_ESI, "edi": UC_X86_REG_EDI,
            "ebp": UC_X86_REG_EBP}


VIRTUAL = 0x40000000                        # a stand-in for the slot 8 answer


def fixed_cases():
    """Five shapes: a name found, a name not found, an empty name, a null name
    and a zero virtual answer."""
    return [(NAME_BUF, 0, VIRTUAL, NODE, 1), (NAME_BUF, 0, VIRTUAL, 0, 2),
            (NAME_BUF, 1, VIRTUAL, NODE, 3), (0, 0, VIRTUAL, NODE, 4),
            (NAME_BUF, 0, 0, NODE, 5)]


def random_case(rng):
    """The name word, the empty flag, the virtual answer, the find answer and
    the seed."""
    return (rng.choice((NAME_BUF, NAME_BUF, NAME_BUF, 0)),
            rng.choice((0, 0, 0, 1)),
            rng.choice((VIRTUAL, VIRTUAL, VIRTUAL, 0)),
            rng.choice((NODE, NODE, 0)), rng.getrandbits(24))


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
                return (f"case {number} FUN_{FUNC:08x} name=0x{case[0]:08x} "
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
    if options.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = options.exe or Path(os.environ.get("D2D_GAME_EXE", ""))
    if not exe or not Path(exe).is_file():
        raise SystemExit("pass --exe /path/to/game.exe (1.14d)")
    digest = hashlib.sha256(Path(exe).read_bytes()).hexdigest()
    if digest != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d (sha256 {digest})")
    message = check(exe, options.seed, options.count)
    if message:
        raise SystemExit(f"FAIL {message}")
    ran = max(options.count, len(fixed_cases()))
    print(f"ok: {ran} cases for FUN_{FUNC:08x} {NAME} "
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