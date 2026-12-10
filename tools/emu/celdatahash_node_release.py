# SPDX-License-Identifier: GPL-3.0-or-later
"""The 0x60aeb0 node release of game.exe 1.14d, against a model transcribed
from its disassembly.

Run: cd tools/emu && .venv/bin/python celdatahash_node_release.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0060aeb0

`FUN_0060aeb0` (47 bytes, 0x60aeb0..0x60aedf) takes the slot table in `ECX` and
a node in `EDX`, reads the one stack word into `ECX` for the free, and returns
with `RET 0x4`. It scales the node's first dword by `0x4` onto `[ECX + 0x800]`,
compares that slot with the node and, when they are equal, stores the node's
`+0x2c` dword into the slot (`LEA EAX,[ECX + EAX*0x4 + 0x800]` recomputes the
same address, and the `JNZ` at `0x60aec3` skips the store when the slot holds
something else). Then `[EBP+0x8]` goes into `ECX` and the pool free
`FUN_0040b480` runs on three stack words: `0x6e5f58`, the string
`.\\SRC\\CelDataHash.cpp`, then `0x3a` and `0`. The free pops those three words
(it is hooked with three), and `POP EBP` / `RET 0x4` leave the frame.

    0060aeb0  PUSH EBP
    0060aeb1  MOV EBP,ESP
    0060aeb3  MOV EAX,dword ptr [EDX]         ; the slot index
    0060aeb5  CMP dword ptr [ECX + EAX*0x4 + 0x800],EDX
    0060aebc  LEA EAX,[ECX + EAX*0x4 + 0x800]
    0060aec3  JNZ 0x0060aeca
    0060aec5  MOV ECX,dword ptr [EDX + 0x2c]  ; the next link of the bucket
    0060aec8  MOV dword ptr [EAX],ECX
    0060aeca  MOV ECX,dword ptr [EBP + 0x8]   ; the node the free takes
    0060aecd  PUSH 0x0
    0060aecf  PUSH 0x3a
    0060aed1  PUSH 0x6e5f58                   ; ".\\SRC\\CelDataHash.cpp"
    0060aed6  CALL 0x0040b480                 ; the pool free
    0060aedb  POP EBP
    0060aedc  RET 0x4

The free is hooked, so what this claims is the slot store and where it lands,
the three words the free is handed, the node the free takes in `ECX`, the
registers, the ESP and the two stack windows. `XrefsTo 0x60aeb0` on 2026-12-10
lists no reference, call or data. The fixed cases walk a slot that matches the
node with a null and a non-null next link, a slot that holds something else, a
zero slot and the last index of the `0x400` entry area; the random cases draw
an index, a slot value, a next link and a freed node at random.
`--mutation-check` plants one defect at a time in the model and requires each
of them to be caught. Checks game.exe only.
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
                               UC_X86_REG_ESI, UC_X86_REG_ESP, UC_X86_REG_EIP)

import emu

FUNC = 0x60AEB0
NAME = "celdatahash_node_release"
FILE_STRING = 0x6E5F58                     # ".\SRC\CelDataHash.cpp"
LINE_NUMBER = 0x3A
FREE = 0x40B480                            # the pool free (chat.md)
FREE_ANSWER = 0x0000CAFE                   # what the hooked free returns
TABLE = emu.HEAP + 0x100000                # the slot table ECX names
SLOT_BASE = 0x800                          # where the slot area starts in it
SLOTS = 0x400                              # entries of four bytes
TABLE_WINDOW = 0x2000                      # the readback of that area
NODE = emu.HEAP + 0x20000                  # the node EDX names
OTHER = emu.HEAP + 0x30000                 # the node the stack word may name
NODE_WINDOW = 0x40
CALL_RETURN = 0x0060AEDB                   # the word the CALL to the free leaves
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
STOCK = bytes.fromhex("558bec"             # PUSH EBP, MOV EBP,ESP
                      "8b02"               # MOV EAX,[EDX]
                      "39948100080000"     # CMP dword[ECX+EAX*4+0x800],EDX
                      "8d848100080000"     # LEA EAX,[ECX+EAX*4+0x800]
                      "7505"               # JNZ 0x60aeca
                      "8b4a2c"             # MOV ECX,[EDX+0x2c]
                      "8908"               # MOV [EAX],ECX
                      "8b4d08"             # MOV ECX,[EBP+0x8]
                      "6a00"               # PUSH 0
                      "6a3a"               # PUSH 0x3a
                      "68585f6e00"         # PUSH 0x6e5f58
                      "e8a505e0ff"         # CALL FUN_0040B480
                      "5d"                 # POP EBP
                      "c20400")            # RET 0x4
MASK = 0xFFFFFFFF
CALL_LIMIT = 1000
STACK_WINDOW = 0x20
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 8                    # the return word and the one stack word
ESP_AFTER_RET = ENTRY_ESP + 8              # the return word, then RET 0x4
EBP_OF = ENTRY_ESP - 4                     # after PUSH EBP
SAVED_EBP = 28                             # the PUSH EBP word, at ENTRY_ESP - 4
FILE_INDEX = 16                            # PUSH 0x6e5f58, at ENTRY_ESP - 0x10
LINE_INDEX = 20                            # PUSH 0x3a, at ENTRY_ESP - 0xc
ZERO_INDEX = 24                            # PUSH 0, at ENTRY_ESP - 0x8
FREE_RETURN_INDEX = 12                     # the CALL return, at ENTRY_ESP - 0x14
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")


class Fatal(Exception):
    """Raised when the entry does not reach its return."""


def pattern(size, seed):
    """A block with no zero byte in it, so a written 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return struct.pack("<I", value & MASK)


def incoming_of(seed):
    """The registers the entry sees: the table in ECX, the node in EDX."""
    low = seed & 0xFFFF
    return {"eax": 0x1A000000 + low, "ebx": 0x2B000000 + low, "ecx": TABLE,
            "edx": NODE, "esi": 0x5E000000 + low, "edi": 0x6F000000 + low,
            "ebp": 0x7FFE0000 + low}


def fixed_cases():
    """Six shapes: a matching slot with a null and a live next link, a slot
    holding another node, a zero slot, the last index, and a freed node that
    is not the one EDX names."""
    return [
        (0x000, NODE, 0x00000000, NODE, 1),
        (0x001, NODE, NODE + 0x1000, NODE, 2),
        (0x010, OTHER, NODE + 0x2000, NODE, 3),
        (0x020, 0x00000000, NODE + 0x3000, NODE, 4),
        (0x3FF, NODE, OTHER, NODE, 5),
        (0x123, NODE, OTHER, OTHER, 6),
    ]


def random_case(rng):
    """An index, a slot value, a next link, a freed node and a seed."""
    index = rng.getrandbits(10)
    slot = rng.choice((NODE, OTHER, 0, rng.getrandbits(32)))
    node = NODE if rng.getrandbits(1) else OTHER
    return (index, slot, rng.getrandbits(32), node, rng.getrandbits(24))


def table_of(index, slot, seed):
    """The 0x2000 bytes the table comes with: a pattern, then the slot set."""
    block = bytearray(pattern(TABLE_WINDOW, seed))
    block[SLOT_BASE + index * 4:SLOT_BASE + index * 4 + 4] = dword(slot)
    return bytes(block)


def node_of(index, next_value, seed):
    """The 0x40 bytes the node comes with: a pattern, the index and the link."""
    block = bytearray(pattern(NODE_WINDOW, seed))
    block[0:4] = dword(index)
    block[0x2C:0x30] = dword(next_value)
    return bytes(block)


def model(case, mutation=None):
    """What the entry should leave: the free it makes, the seven registers, the
    ESP and the three readback blocks."""
    (index, slot, next_value, freed, seed) = case
    incoming = incoming_of(seed)
    slot_at = TABLE + SLOT_BASE + index * 4
    if mutation == "slot_off_by_0x800":
        slot_at = TABLE + index * 4
    elif mutation == "index_scaled_by_8":
        slot_at = TABLE + SLOT_BASE + index * 8
    elif mutation == "index_scaled_by_16":
        slot_at = TABLE + SLOT_BASE + index * 16
    held = slot
    if mutation == "unlink_test_is_zero":
        held = 0
    matched = held == NODE
    if mutation == "unlink_unconditional":
        matched = True
    if mutation == "unlink_never":
        matched = False
    block = bytearray(pattern(TABLE_WINDOW, seed))
    block[SLOT_BASE + index * 4:SLOT_BASE + index * 4 + 4] = dword(slot)
    if matched:
        if mutation == "slot_gets_node":
            stored = NODE
        elif mutation == "slot_gets_index":
            stored = index
        else:
            stored = next_value
        if mutation == "next_field_is_0x28":
            stored = int.from_bytes(pattern(NODE_WINDOW, seed)[0x2C - 4:0x2C],
                                     "little")
        if mutation == "stored_is_null":
            stored = 0
        if TABLE <= slot_at <= TABLE + TABLE_WINDOW - 4:
            block[slot_at - TABLE:slot_at - TABLE + 4] = dword(stored)
    if mutation == "table_written_elsewhere":
        block[0:4] = dword(NODE)
    node = node_of(index, next_value, seed)
    if mutation == "node_link_cleared":
        node = node[0:0x2C] + dword(0) + node[0x30:]
    calls = [("free", (freed if mutation != "free_node_is_table" else TABLE,
                       FILE_STRING if mutation != "free_file_wrong" else NODE,
                       LINE_NUMBER if mutation != "free_line_wrong" else 0x3B,
                       0 if mutation != "free_zero_wrong" else 1))]
    if mutation == "free_not_called":
        calls = []
    registers = dict(incoming)
    registers["eax"] = FREE_ANSWER if mutation != "free_not_called" else 0
    registers["ecx"] = freed
    if mutation == "ecx_is_index":
        registers["ecx"] = index
    if mutation == "eax_clobbered":
        registers["eax"] = 0
    if mutation == "ebx_clobbered":
        registers["ebx"] = 0
    if mutation == "edx_clobbered":
        registers["edx"] = 0
    if mutation == "esi_clobbered":
        registers["esi"] = 0
    if mutation == "edi_clobbered":
        registers["edi"] = 0
    if mutation == "ebp_not_restored":
        registers["ebp"] = EBP_OF
    below = bytearray(pattern(STACK_WINDOW, seed))
    below[SAVED_EBP:SAVED_EBP + 4] = dword(incoming["ebp"])
    below[FILE_INDEX:FILE_INDEX + 4] = dword(FILE_STRING)
    below[LINE_INDEX:LINE_INDEX + 4] = dword(LINE_NUMBER)
    below[ZERO_INDEX:ZERO_INDEX + 4] = dword(0)
    below[FREE_RETURN_INDEX:FREE_RETURN_INDEX + 4] = dword(CALL_RETURN)
    if mutation == "saved_ebp_missing":
        below[SAVED_EBP:SAVED_EBP + 4] = pattern(STACK_WINDOW, seed)[SAVED_EBP:
                                                                     SAVED_EBP + 4]
    if mutation == "free_return_missing":
        below[FREE_RETURN_INDEX:FREE_RETURN_INDEX + 4] = pattern(
            STACK_WINDOW, seed)[FREE_RETURN_INDEX:FREE_RETURN_INDEX + 4]
    if mutation == "line_word_wrong":
        below[LINE_INDEX:LINE_INDEX + 4] = dword(0x3B)
    if mutation == "below_written":
        below[0:4] = dword(0)
    above = dword(emu.RET_MAGIC) + dword(freed) + pattern(STACK_WINDOW, seed)[8:]
    if mutation == "above_written":
        above = dword(0) + above[4:]
    esp = ESP_AFTER_RET
    if mutation == "esp_off_by_four":
        esp = ESP_AFTER_RET - 4
    elif mutation == "esp_off_by_eight":
        esp = ESP_AFTER_RET - 8
    bundle = {"calls": tuple(calls), "esp": esp, "table": bytes(block),
              "node": node, "below": bytes(below), "above": bytes(above)}
    bundle.update(registers)
    return bundle


MUTATIONS = ("slot_off_by_0x800", "index_scaled_by_8", "index_scaled_by_16",
             "unlink_test_is_zero", "unlink_unconditional", "unlink_never",
             "slot_gets_node", "slot_gets_index", "next_field_is_0x28",
             "stored_is_null", "table_written_elsewhere", "node_link_cleared",
             "free_not_called", "free_node_is_table", "free_file_wrong",
             "free_line_wrong", "free_zero_wrong", "ecx_is_index",
             "line_word_wrong", "eax_clobbered", "ebx_clobbered",
             "edx_clobbered", "esi_clobbered", "edi_clobbered",
             "ebp_not_restored", "saved_ebp_missing", "free_return_missing",
             "below_written", "above_written", "esp_off_by_four",
             "esp_off_by_eight")


def hexcalls(calls):
    """The call log with its words in hex, so a failure line stays readable."""
    return "(" + ", ".join(f"('{name}', ({', '.join(f'0x{v:08x}' for v in words)}))"
                           for name, words in calls) + ")"


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if key == "calls":
        return f"got={hexcalls(got)} want={hexcalls(want)}"
    if key in ("table", "node", "below", "above"):
        for index in range(min(len(got), len(want))):
            if got[index] != want[index]:
                return (f"first difference at +0x{index:x}: got=0x{got[index]:02x} "
                        f"want=0x{want[index]:02x} (length {len(got)}/{len(want)})")
        return f"length got={len(got)} want={len(want)}"
    if isinstance(got, int) and isinstance(want, int):
        return f"got=0x{got:08x} want=0x{want:08x}"
    return f"got={got!r} want={want!r}"


class Rig:
    """One emulator with the pool free hooked; each case refills the blocks."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        if bytes(machine.read(FUNC, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} does not carry the {len(STOCK)} body "
                             f"bytes the oracle rebuilds")
        self.calls = []
        machine.hook(FREE, self.on_free, 3)

    def on_free(self, current):
        """FUN_0040B480: the node in ECX and the three stack words."""
        self.calls.append(("free", (current.mu.reg_read(UC_X86_REG_ECX),
                                    current.arg(0), current.arg(1),
                                    current.arg(2))))
        return FREE_ANSWER

    def run(self, case):
        """(index, slot, next, freed, seed): run the entry and read back."""
        machine = self.machine
        mu = machine.mu
        incoming = incoming_of(case[4])
        self.calls = []
        mu.mem_write(TABLE, table_of(case[0], case[1], case[4]))
        mu.mem_write(NODE, node_of(case[0], case[2], case[4]))
        mu.mem_write(OTHER, pattern(NODE_WINDOW, case[4]))
        mu.mem_write(ENTRY_ESP - STACK_WINDOW, pattern(STACK_WINDOW, case[4]))
        mu.mem_write(ENTRY_ESP, pattern(STACK_WINDOW, case[4]))
        machine.call(FUNC, case[3], limit=CALL_LIMIT,
                     regs=dict((name, incoming[name]) for name in REGISTERS))
        result = {"calls": tuple(self.calls),
                  "esp": mu.reg_read(UC_X86_REG_ESP),
                  "eip": mu.reg_read(UC_X86_REG_EIP),
                  "table": bytes(mu.mem_read(TABLE, TABLE_WINDOW)),
                  "node": bytes(mu.mem_read(NODE, NODE_WINDOW)),
                  "below": bytes(mu.mem_read(ENTRY_ESP - STACK_WINDOW,
                                             STACK_WINDOW)),
                  "above": bytes(mu.mem_read(ENTRY_ESP, STACK_WINDOW))}
        result.update(dict((name, mu.reg_read(getattr(x86_const,
                                                      "UC_X86_REG_" + name.upper())))
                           for name in REGISTERS))
        return result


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
        for key in ("calls", "esp", "table", "node", "below", "above") + REGISTERS:
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} seed=0x{case[4]:08x} {key}: "
                        f"{describe(key, got[key], want[key])}")
        if got["eip"] != emu.RET_MAGIC:
            return (f"case {number} FUN_{FUNC:08x} did not return: "
                    f"eip=0x{got['eip']:08x}")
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
    print(f"ok: {options.count} cases for FUN_{FUNC:08x} {NAME} "
          f"({len(fixed_cases())} of them fixed)")
    if options.mutation_check:
        for name in MUTATIONS:
            message = check(exe, options.seed, options.count, name)
            if not message:
                raise SystemExit(f"MUTATION NOT CAUGHT: {name}")
            print(f"caught FUN_{FUNC:08x}.{name}: {message}")
        print(f"ok: {len(MUTATIONS)} mutations caught for FUN_{FUNC:08x}")


if __name__ == "__main__":
    main()