# SPDX-License-Identifier: GPL-3.0-or-later
"""The 0x564400 counter chain splice of game.exe 1.14d, against a model
transcribed from its disassembly.

Run: cd tools/emu && .venv/bin/python counter_chain_reinsert.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00564400

`FUN_00564400` (90 bytes, 0x564400..0x56445a) is a fastcall over ECX, a list
header and EDX, a record. EAX is a delta. The delta is added to the record's first
word (`ADD dword ptr [EDX],EAX`), and the walk uses the resulting 32-bit word as
the counter. For each record it subtracts the counter from the record's key, wraps
the result to 32 bits and stops on the first record whose difference is signed
nonpositive, or on the end marker: with counter `0x7ffffff8` and key `0x80000008`
the difference is `0x10`, so the walk continues even though a direct signed
comparison would stop. The record's own links, which live 0xc past the key, are
spliced into a chain of other records. The chain hangs off the header: word `+8`
of the header holds the link address of the first record (0xc past the record
base), or the address `header + 8` when the chain is empty, and that same
`header + 8` address is the end marker, so a header whose `+8` reads itself
holds no record. Each record keeps its key at its base and its link pair 0xc
above, the successor at `+0` of the link address and the predecessor at `+4`.
The record is put in front of the record whose link address the walk stopped on.
The two lines `0x6c` and `0x6d` guard a zero walk result in EAX and a zero link
slot; the record in EDX is dereferenced by the first instruction and a null
link during the walk, before the EAX test. A chain the entry can walk keeps both
non-zero, and the hooks below record that neither runs.

    00564400  ADD dword ptr [EDX],EAX    ; the record's counter takes the delta
    00564402  MOV EAX,dword ptr [ECX + 0x8]
    00564405  ADD ECX,0x8                ; ECX becomes the end marker
    00564408  CMP EAX,ECX
    0056440a  PUSH ESI
    0056440b  MOV ESI,dword ptr [EDX]    ; ESI carries the new counter
    0056440d  JZ 0x00564420              ; an empty chain skips the walk
    0056440f  PUSH EDI
    00564410  MOV EDI,dword ptr [EAX + -0xc]
    00564413  SUB EDI,ESI
    00564415  TEST EDI,EDI
    00564417  JLE 0x0056441f             ; this key is not above the counter
    00564419  MOV EAX,dword ptr [EAX]
    0056441b  CMP EAX,ECX
    0056441d  JNZ 0x00564410
    0056441f  POP EDI
    00564420  TEST EAX,EAX
    00564422  LEA ECX,[EDX + 0xc]        ; the record's link slot
    00564425  POP ESI
    00564426  JNZ 0x00564444
    00564428  PUSH 0x6c
    0056442a  CALL 0x00408090            ; the call site, 0x56442f
    0056442f  PUSH EAX
    00564430  PUSH 0x6cc837
    00564435  CALL 0x00408a60            ; the diagnostic
    0056443a  ADD ESP,0xc
    0056443d  PUSH -0x1
    0056443f  CALL 0x00681e09            ; the fatal exit
    00564444  TEST ECX,ECX
    00564446  JNZ 0x0056444c
    00564448  PUSH 0x6d
    0056444a  JMP 0x0056442a
    0056444c  MOV dword ptr [ECX],EAX    ; record -> successor
    0056444e  MOV EDX,dword ptr [EAX + 0x4]
    00564451  MOV dword ptr [ECX + 0x4],EDX
    00564454  MOV dword ptr [EDX],ECX    ; predecessor -> successor = record
    00564456  MOV dword ptr [EAX + 0x4],ECX
    00564459  RET

ESI and EDI come back as they went in, so the entry answers with EAX holding the
link address it landed in front of (a record's link address, or the end-marker
address `header + 8`), ECX the new record's link slot (`EDX + 0xc`) and EDX the
old predecessor link address. `XrefsTo 0x564400` on 2026-12-10 lists two calls, both in
`FUN_005645e0` (GAME/Task.cpp per game-srcfiles.tsv): one at `0x564754` with a
delta of `0x28` and one at `0x5647ff` with a delta of 0 under
`EnterCriticalSection`. Each reads word `+0` of the header afterwards and the
second turns it into `value * 0x18 + 0x88c7a8`, an array the callers bound at 32
(`CMP ESI,0x20` at `0x56475b`). `DumpBytes 0x564400 0x56445a 90` on 2026-12-10.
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

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x564400
NAME = "counter_chain_reinsert"
ADDRESS_CALL = 0x408090                     # FUN_00408090, hands back its call site
REPORT = 0x408A60                           # FUN_00408a60, the diagnostic
FATAL_EXIT = 0x681E09                       # FUN_00681e09, exit(-1)
NAME_WORD = 0x6CC837                        # the name the diagnostic takes
LINE_NULL_RECORD = 0x6C                     # the line a null record from the walk pushes
LINE_NULL_LINK = 0x6D                       # the line a null link slot pushes
SITE = 0x56442F                             # the address FUN_00408090 hands back
COUNT_FIELD = 0x0                           # the header word the callers read as a count
MARK_FIELD = 0x8                            # the header word that is also the end marker
LINK_NEXT = 0x0                             # a record's successor
LINK_PREV = 0x4                             # a record's predecessor
NODE_KEY = 0xC                              # a record's key sits this far below its links
NODE_STRIDE = 0x20                          # the spacing the case gives the records
HEADER = emu.HEAP + 0x100000                # the list header the case builds
HEADER_SIZE = 0x20
RECORD = emu.HEAP + 0x200000                # the record the case passes as EDX
RECORD_SIZE = 0x20
CHAIN = emu.HEAP + 0x300000                 # the records already in the chain
CHAIN_SIZE = 0x140
GUARD = emu.HEAP + 0x40000                  # a region the entry must not touch
GUARD_SIZE = 0x20
MASK = 0xFFFFFFFF
CALL_LIMIT = 20000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 4                     # the return word only; ECX and EDX come in registers
ESP_AFTER_RET = ENTRY_ESP + 4
WIN_BASE = ENTRY_ESP - 8                    # the two pushes at 0x56440a and 0x56440f
WIN_SIZE = 8
WIN_SAVED_EDI = 0x00                        # WIN_BASE, the PUSH EDI at 0x56440f
WIN_SAVED_ESI = 0x04                        # WIN_BASE + 0x4, the PUSH ESI at 0x56440a
ABOVE_SIZE = 4                              # the return word
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")


class Fatal(Exception):
    """Raised inside the FUN_00681e09 hook, which the real code does not pass."""


def pattern(size, seed):
    """Memory with no zero byte in it, so a written 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return struct.pack("<I", value & MASK)


def signed(value):
    """A word read as a signed difference, the way TEST and JLE read it."""
    return value - (1 << 32) if value & 0x80000000 else value


def node_of(index):
    """The address of record `index` in the chain the case lays out."""
    return CHAIN + NODE_KEY + index * NODE_STRIDE


def incoming_of(seed):
    """The registers the entry sees; it reads none of them but ECX and EDX."""
    low = seed & 0xFFFF
    return {"eax": 0x1A000000 + low, "ebx": 0x2B000000 + low,
            "ecx": 0x3C000000 + low, "edx": 0x4D000000 + low,
            "esi": 0x5E000000 + low, "edi": 0x6F000000 + low,
            "ebp": 0x7FFE0000 + low}


EQUAL_STOP = -2                       # stop_index value: record 0's key equals the counter


def chain_keys(acc, length, stop_index):
    """One key per record. The records below `stop_index` sit above the counter;
    the record at `stop_index` sits one below it, so the walk stops there; a
    `stop_index` of EQUAL_STOP puts record 0's key equal to the counter."""
    keys = []
    for index in range(length):
        if index == stop_index:
            keys.append((acc - 1) & MASK)
        elif stop_index == EQUAL_STOP and index == 0:
            keys.append(acc)
        else:
            keys.append((acc + 0x10 * (index + 1)) & MASK)
    return keys


def successor_of(case, node):
    """The record after `node`, or the end marker past the last one."""
    length = case[2]
    if node == HEADER + MARK_FIELD:
        return node
    index = (node - CHAIN - NODE_KEY) // NODE_STRIDE
    return node_of(index + 1) if index + 1 < length else HEADER + MARK_FIELD


def walk(case):
    """(the record the new one lands in front of, that record's predecessor)."""
    counter, delta, length, stop_index, _seed, mutation = case
    acc = (counter + delta) & MASK
    if length == 0:
        return HEADER + MARK_FIELD, HEADER + MARK_FIELD
    keys = chain_keys(acc, length, stop_index)
    if mutation == "walk_key_test_is_dropped":
        index = length
    elif mutation == "walk_key_test_is_inverted":
        index = next((i for i in range(length)
                      if signed((keys[i] - acc) & MASK) > 0), length)
    elif mutation == "walk_starts_at_the_second_record":
        index = next((i for i in range(1, length)
                      if signed((keys[i] - acc) & MASK) <= 0), length)
    elif mutation == "walk_key_offset_is_wrong":
        index = length
        for i in range(length):
            word = successor_of(case, node_of(i))
            if signed((word - acc) & MASK) <= 0:
                index = i
                break
    else:
        index = next((i for i in range(length)
                      if signed((keys[i] - acc) & MASK) <= 0), length)
    if index >= length:
        return HEADER + MARK_FIELD, node_of(length - 1)
    return node_of(index), node_of(index - 1) if index else HEADER + MARK_FIELD


def splice_words(case, cur, predecessor, counter_value):
    """The dwords the splice puts down, as (address, value) pairs."""
    mutation = case[5]
    new = RECORD + NODE_KEY
    if mutation == "splice_is_not_performed":
        return []
    if mutation == "insert_is_behind_the_record":
        successor = successor_of(case, cur)
        return [(new + LINK_PREV, cur), (new + LINK_NEXT, successor),
                (successor + LINK_PREV, new), (cur + LINK_NEXT, new)]
    pairs = [(new + LINK_NEXT, cur), (new + LINK_PREV, predecessor),
             (predecessor + LINK_NEXT, new), (cur + LINK_PREV, new)]
    if mutation == "splice_next_offset_is_wrong":
        pairs[0] = (new + 0x8, cur)
    elif mutation == "splice_prev_offset_is_wrong":
        pairs[1] = (new + 0x8, predecessor)
    elif mutation == "splice_successor_is_the_next_record":
        pairs[0] = (new + LINK_NEXT, successor_of(case, cur))
    elif mutation == "splice_predecessor_is_the_record_itself":
        return [(new + LINK_NEXT, cur), (new + LINK_PREV, cur),
                (cur + LINK_NEXT, new), (cur + LINK_PREV, new)]
    if mutation == "head_field_is_not_updated" and predecessor == HEADER + MARK_FIELD:
        pairs = [pairs[0], pairs[1], pairs[3]]
    if mutation == "tail_field_is_not_updated" and cur == HEADER + MARK_FIELD:
        pairs = pairs[:3]
    return pairs


def apply_writes(images, pairs):
    """Put each dword where the entry would put it."""
    for address, value in pairs:
        for name, base in (("header", HEADER), ("chain", CHAIN), ("record", RECORD)):
            body = images[name]
            if base <= address < base + len(body):
                offset = address - base
                body[offset:offset + 4] = dword(value)
                break


def seed_header(case):
    """The header: a count word, a filler and the end marker's two links."""
    _counter, _delta, length, _stop, _seed, _mutation = case
    body = bytearray(pattern(HEADER_SIZE, _seed))
    body[COUNT_FIELD:COUNT_FIELD + 4] = dword(length)
    body[MARK_FIELD:MARK_FIELD + 4] = dword(node_of(0) if length else HEADER + MARK_FIELD)
    body[MARK_FIELD + 4:MARK_FIELD + 8] = dword(node_of(length - 1) if length
                                                else HEADER + MARK_FIELD)
    return body


def seed_chain(case):
    """The records already in the chain: a key, a gap and the two links."""
    counter, delta, length, stop_index, seed, _mutation = case
    acc = (counter + delta) & MASK
    body = bytearray(pattern(CHAIN_SIZE, seed))
    for index, key in enumerate(chain_keys(acc, length, stop_index)):
        offset = index * NODE_STRIDE
        body[offset:offset + 4] = dword(key)
        body[offset + NODE_KEY:offset + NODE_KEY + 4] = dword(successor_of(case, node_of(index)))
        body[offset + NODE_KEY + 4:offset + NODE_KEY + 8] = dword(
            node_of(index - 1) if index else HEADER + MARK_FIELD)
    return body


def seed_record(case):
    """The record the entry splices: its counter and, left as memory, its links."""
    counter, _delta, _length, _stop, seed, _mutation = case
    body = bytearray(pattern(RECORD_SIZE, seed))
    body[0:4] = dword(counter)
    return body


def guard_of(case):
    return pattern(GUARD_SIZE, case[4])


def above_of(case):
    """The return word the entry came in on."""
    above = bytearray(pattern(ABOVE_SIZE, case[4]))
    above[0:4] = dword(0 if case[5] == "return_word_written" else emu.RET_MAGIC)
    return above


def model(case, mutation=None):
    """What the entry leaves behind: the counter, the four links, the registers
    and the two words it pushed."""
    counter, delta, length, _stop, seed, _mutation = case
    tag = mutation
    incoming = incoming_of(seed)
    acc = (counter + delta) & MASK
    cur, predecessor = walk(case)
    counter_value = acc
    if tag == "delta_is_not_added":
        counter_value = counter
    elif tag == "delta_is_added_twice":
        counter_value = (counter + 2 * delta) & MASK
    images = {"header": seed_header(case), "chain": seed_chain(case),
              "record": seed_record(case)}
    if tag == "delta_offset_is_wrong":
        images["record"][4:8] = dword(acc)
    else:
        images["record"][0:4] = dword(counter_value)
    apply_writes(images, splice_words(case, cur, predecessor, counter_value))
    if tag == "count_word_is_rewritten":
        images["header"][COUNT_FIELD:COUNT_FIELD + 4] = dword(0)
    if tag == "key_words_are_rewritten":
        for index in range(length):
            offset = index * NODE_STRIDE
            images["chain"][offset:offset + 4] = dword(0)

    registers = dict(incoming)
    registers["eax"] = cur
    registers["ecx"] = RECORD + NODE_KEY
    registers["edx"] = predecessor
    if tag == "eax_is_the_new_record":
        registers["eax"] = RECORD + NODE_KEY
    if tag == "edx_is_the_successor":
        registers["edx"] = successor_of(case, cur)
    if tag == "esi_is_not_restored":
        registers["esi"] = acc
    if tag == "edi_is_not_restored":
        registers["edi"] = 0

    win = bytearray(pattern(WIN_SIZE, seed))
    if tag != "push_esi_is_missing":
        win[WIN_SAVED_ESI:WIN_SAVED_ESI + 4] = dword(incoming["esi"])
    if length and tag != "push_edi_is_missing":
        win[WIN_SAVED_EDI:WIN_SAVED_EDI + 4] = dword(incoming["edi"])

    esp = ESP_AFTER_RET
    if tag == "esp_is_the_entry":
        esp = ENTRY_ESP
    elif tag == "esp_is_inside_the_window":
        esp = ENTRY_ESP - 8

    return {"calls": (), "ended": "return", "registers": registers, "esp": esp,
            "win": bytes(win), "header": bytes(images["header"]),
            "chain": bytes(images["chain"]), "record": bytes(images["record"]),
            "guard": b"" if tag == "guard_is_written" else guard_of(case),
            "above": above_of(case)}


MUTATIONS = ("delta_is_not_added", "delta_is_added_twice", "delta_offset_is_wrong",
             "walk_key_test_is_dropped", "walk_key_test_is_inverted",
             "walk_starts_at_the_second_record", "walk_key_offset_is_wrong",
             "splice_is_not_performed", "insert_is_behind_the_record",
             "splice_next_offset_is_wrong", "splice_prev_offset_is_wrong",
             "splice_successor_is_the_next_record",
             "splice_predecessor_is_the_record_itself", "head_field_is_not_updated",
             "tail_field_is_not_updated", "count_word_is_rewritten",
             "key_words_are_rewritten", "eax_is_the_new_record",
             "edx_is_the_successor", "esi_is_not_restored", "edi_is_not_restored",
             "push_esi_is_missing", "push_edi_is_missing", "guard_is_written",
             "return_word_written", "esp_is_the_entry", "esp_is_inside_the_window")


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if key == "registers":
        for name in want:
            if got[name] != want[name]:
                return f"{name}: got=0x{got[name]:08x} want=0x{want[name]:08x}"
        return "registers differ but no field does"
    if key == "calls":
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


STOCK = bytes.fromhex("".join((
    "0102",                                   # ADD dword ptr [EDX],EAX
    "8b4108",                                 # MOV EAX,dword ptr [ECX + 0x8]
    "83c108",                                 # ADD ECX,0x8
    "3bc1",                                   # CMP EAX,ECX
    "56",                                     # PUSH ESI
    "8b32",                                   # MOV ESI,dword ptr [EDX]
    "7411",                                   # JZ 0x00564420
    "57",                                     # PUSH EDI
    "8b78f4",                                 # MOV EDI,dword ptr [EAX + -0xc]
    "2bfe",                                   # SUB EDI,ESI
    "85ff",                                   # TEST EDI,EDI
    "7e06",                                   # JLE 0x0056441f
    "8b00",                                   # MOV EAX,dword ptr [EAX]
    "3bc1",                                   # CMP EAX,ECX
    "75f1",                                   # JNZ 0x00564410
    "5f",                                     # POP EDI
    "85c0",                                   # TEST EAX,EAX
    "8d4a0c",                                 # LEA ECX,[EDX + 0xc]
    "5e",                                     # POP ESI
    "751c",                                   # JNZ 0x00564444
    "6a6c",                                   # PUSH 0x6c
    "e8613ceaff",                             # CALL 0x00408090
    "50",                                     # PUSH EAX
    "6837c86c00",                             # PUSH 0x6cc837
    "e82646eaff",                             # CALL 00408a60
    "83c40c",                                 # ADD ESP,0xc
    "6aff",                                   # PUSH -0x1
    "e8c5d91100",                             # CALL 0x00681e09
    "85c9",                                   # TEST ECX,ECX
    "7504",                                   # JNZ 0x0056444c
    "6a6d",                                   # PUSH 0x6d
    "ebde",                                   # JMP 0x0056442a
    "8901",                                   # MOV dword ptr [ECX],EAX
    "8b5004",                                 # MOV EDX,dword ptr [EAX + 0x4]
    "895104",                                 # MOV dword ptr [ECX + 0x4],EDX
    "890a",                                   # MOV dword ptr [EDX],ECX
    "894804",                                 # MOV dword ptr [EAX + 0x4],ECX
    "c3",                                     # RET
)))
assert len(STOCK) == 0x56445A - FUNC, f"STOCK is {len(STOCK)} bytes"


class Rig:
    """One emulator running the entry with the three error callees hooked and the
    header, the chain, the record, the guard and the stack around the entry the
    case seeds."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        if bytes(machine.read(FUNC, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} does not carry the {len(STOCK)} body "
                             f"bytes the oracle rebuilds")
        self.calls = []
        self.exit_esp = 0
        machine.hook(ADDRESS_CALL, self.on_address, 0)
        machine.hook(REPORT, self.on_report, 0)
        machine.hook(FATAL_EXIT, self.on_exit, 0)

    def on_address(self, current):
        """FUN_00408090: four bytes that hand back the address their CALL left."""
        site = current.r32(current.mu.reg_read(UC_X86_REG_ESP))
        self.calls.append(("address", (site,)))
        return site

    def on_report(self, current):
        """FUN_00408a60: the name, the call site and the line, and 0."""
        self.calls.append(("report", tuple(current.arg(index) for index in range(3))))
        return 0

    def on_exit(self, current):
        """FUN_00681e09: the fatal exit, which the real code does not pass."""
        self.exit_esp = current.mu.reg_read(UC_X86_REG_ESP)
        self.calls.append(("exit", (current.arg(0),)))
        raise Fatal(current.arg(0))

    def run(self, case):
        """(the counter, the delta, the record count, the stop index, the seed,
        the mutation this run plays)."""
        counter, delta, length, stop_index, seed, _mutation = case
        machine = self.machine
        mu = machine.mu
        self.calls = []
        self.exit_esp = 0
        mu.mem_write(HEADER, bytes(seed_header(case)))
        mu.mem_write(CHAIN, bytes(seed_chain(case)))
        mu.mem_write(RECORD, bytes(seed_record(case)))
        mu.mem_write(GUARD, guard_of(case))
        mu.mem_write(WIN_BASE, pattern(WIN_SIZE, seed))
        mu.mem_write(ENTRY_ESP, pattern(ABOVE_SIZE, seed))
        incoming = incoming_of(seed)
        incoming["ecx"] = HEADER
        incoming["edx"] = RECORD
        incoming["eax"] = delta
        ended = "return"
        try:
            machine.call(FUNC, limit=CALL_LIMIT, regs=incoming)
        except Fatal:
            ended = "exit"
        return {"calls": tuple(self.calls), "ended": ended,
                "registers": dict((name, mu.reg_read(REGISTER[name]))
                                  for name in REGISTERS),
                "esp": (self.exit_esp if ended == "exit"
                        else mu.reg_read(UC_X86_REG_ESP)),
                "win": bytes(mu.mem_read(WIN_BASE, WIN_SIZE)),
                "header": bytes(mu.mem_read(HEADER, HEADER_SIZE)),
                "chain": bytes(mu.mem_read(CHAIN, CHAIN_SIZE)),
                "record": bytes(mu.mem_read(RECORD, RECORD_SIZE)),
                "guard": bytes(mu.mem_read(GUARD, GUARD_SIZE)),
                "above": bytes(mu.mem_read(ENTRY_ESP, ABOVE_SIZE))}


REGISTER = {"eax": UC_X86_REG_EAX, "ebx": UC_X86_REG_EBX, "ecx": UC_X86_REG_ECX,
            "edx": UC_X86_REG_EDX, "esi": UC_X86_REG_ESI, "edi": UC_X86_REG_EDI,
            "ebp": UC_X86_REG_EBP}


def check(exe, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rig = Rig(str(exe))
    rng = random.Random(seed)
    fixed = fixed_cases()
    cases = [case + (mutation,) for case in fixed]
    cases.extend(case + (mutation,) for case in
                 (random_case(rng) for _ in range(max(0, count - len(fixed)))))
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model(case, mutation)
        for key in want:
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} counter=0x{case[0]:08x} "
                        f"delta=0x{case[1]:08x} records={case[2]} stop={case[3]} "
                        f"{key}: {describe(key, got[key], want[key])}")
        eip = rig.machine.mu.reg_read(UC_X86_REG_EIP)
        if got["ended"] == "return" and eip != emu.RET_MAGIC:
            return (f"case {number} FUN_{FUNC:08x} did not return: "
                    f"eip=0x{eip:08x}")
    return None


def fixed_cases():
    """Six shapes: the walk stopping on the second record, running to the end
    marker with no delta, stopping on the first record across a counter wrap, an
    empty chain, a negative delta, and a record whose key equals the counter."""
    return [(0x00000064, 0x28, 3, 1, 3), (0x12345678, 0x00, 5, -1, 5),
            (0xFFFFFFF0, 0x20, 2, 0, 7), (0x00000000, 0x00, 0, -1, 11),
            (0x000000C8, 0xFFFFFFFC, 4, 2, 13), (0x00000050, 0x10, 2, EQUAL_STOP, 17)]


def random_case(rng):
    """A counter, a delta, a record count, the index the keys stop on and a seed."""
    length = rng.choice((0, 1, 1, 2, 3, 4, 5, 6))
    stop = rng.choice((-1, 0, 0, 1, 2, 3, 4, 5, length - 1 if length else -1))
    delta = rng.choice((0, 1, 0x28, 0xFFFFFFFC, 0x7FFFFFFF, 0x80000000,
                        rng.getrandbits(32)))
    return (rng.getrandbits(32), delta, length, stop, rng.getrandbits(24))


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