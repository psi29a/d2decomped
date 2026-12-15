# SPDX-License-Identifier: GPL-3.0-or-later
"""The 0x411740 Storm bucket lookup of game.exe 1.14d, against a model
transcribed from its disassembly.

Run: cd tools/emu && .venv/bin/python storm_bucket_lock_lookup.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00411740

`FUN_00411740` (89 bytes, 0x411740..0x411799) takes the hash in `EBX` and two
stack words, an index-out pointer and a release flag. The low byte of the key is
the bucket; the bucket's `CRITICAL_SECTION` at `0x776cc0 + bucket * 0x18` is
entered, the bucket goes into the index-out cell, and then the bucket's list head
at `0x7768b8 + bucket * 4` is walked, comparing dword `+4` of each block against
the full key. A block whose `+4` word equals the key is returned with the section
still held. A walk that runs off the end returns 0, and the release flag then
decides whether `LeaveCriticalSection` runs: with the flag set the section is left
and the index-out cell set to `-1`, with it clear the cell keeps the bucket. The
`LEA ESP,[ESP]` at 0x411769 changes nothing.

    00411740  PUSH EBP
    00411741  MOV EBP,ESP
    00411743  PUSH ESI
    00411744  MOVZX ESI,BL                  ; the bucket, key & 0xff
    00411747  PUSH EDI
    00411748  LEA EAX,[ESI + ESI*0x2]
    0041174b  LEA EDI,[EAX*0x8 + 0x776cc0]  ; the bucket's CRITICAL_SECTION
    00411752  PUSH EDI
    00411753  CALL dword ptr [0x006cc218]   ; EnterCriticalSection
    00411759  MOV EAX,dword ptr [EBP + 0x8] ; the index-out pointer
    0041175c  MOV dword ptr [EAX],ESI
    0041175e  MOV EAX,dword ptr [ESI*0x4 + 0x7768b8]
    00411765  TEST EAX,EAX
    00411767  JZ 0x0041177b
    00411769  LEA ESP,[ESP]                 ; a no-op
    00411770  CMP dword ptr [EAX + 0x4],EBX
    00411773  JZ 0x00411793
    00411775  MOV EAX,dword ptr [EAX]
    00411777  TEST EAX,EAX
    00411779  JNZ 0x00411770
    0041177b  CMP dword ptr [EBP + 0xc],0x0 ; the release flag
    0041177f  JZ 0x00411791
    00411781  PUSH EDI
    00411782  CALL dword ptr [0x006cc214]   ; LeaveCriticalSection
    00411788  MOV ECX,dword ptr [EBP + 0x8]
    0041178b  MOV dword ptr [ECX],0xffffffff
    00411791  XOR EAX,EAX
    00411793  POP EDI
    00411794  POP ESI
    00411795  POP EBP
    00411796  RET 0x8

Both imports sit in slots, so the oracle stores a stand-in slot in each and
answers them itself. The epilogue pins their stack cleaning: `POP EDI` has to read
the slot `PUSH EDI` wrote, which needs the call that ran last to take its word.
`0x776cc0` holds 256 `CRITICAL_SECTION`s and `0x7768b8` the 256 list heads of the
same 256 buckets (chat-ignorelist.md); `FUN_00411710` (`storm_handle_lock`)
enters the same lock expression and `FUN_004117d0` (`storm_block_lock_release`)
leaves it. `XrefsTo 0x411740` on 2026-12-10 lists no reference.
`DumpBytes 0x411740 0x411799 89` on 2026-12-10.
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
FUNC = 0x411740
NAME = "storm_bucket_lock_lookup"
ENTER_IMPORT = 0x6CC218                        # the import slot EnterCriticalSection sits in
LEAVE_IMPORT = 0x6CC214                        # the import slot LeaveCriticalSection sits in
HEAD_TABLE = 0x7768B8                          # the 256 bucket list heads
HEAD_SIZE = 0x400                              # 256 slots of 4 bytes
LOCK_TABLE = 0x776CC0                          # the 256 bucket CRITICAL_SECTIONs
RECORD_SIZE = 0x18                             # one CRITICAL_SECTION, index * 3 * 8
RECORD_WRONG_STRIDE = 0x10                     # the stride a wrong reading would use
BUCKET_MASK = 0xFF                             # MOVZX ESI,BL
NODE_NEXT = 0x0                                # the link a block carries
NODE_KEY = 0x4                                 # the word compared against the key
NODE_SIZE = 0x8                                 # the link and the key word
CHAIN = emu.HEAP + 0x100000                    # where the case lays the bucket's blocks
INDEX_CELL = emu.HEAP + 0x200000               # the index-out pointer the case passes
GUARD = emu.HEAP + 0x40000                     # a region the entry must not touch
GUARD_SIZE = 0x20
ENTER_RETURN = 0x411759                        # the address the CALL at 0x411753 left
LEAVE_RETURN = 0x411788                        # the address the CALL at 0x411782 left
ENTER_RETURN_WRONG = 0x411758                  # one byte short of it
LEAVE_RETURN_WRONG = 0x411787                  # one byte short of it
INDEX_WORDS_SIZE = 8                           # the index-out cell and the word after it
MASK = 0xFFFFFFFF
CALL_LIMIT = 20000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 4 * (1 + 2)              # the return word and the two stack words
ESP_AFTER_RET = ENTRY_ESP + 4 * (1 + 2)
WIN_BASE = ENTRY_ESP - 0x14                    # the deepest slot the entry pushes
WIN_SIZE = 0x14                               # up to ENTRY_ESP - 0x4
WIN_CALL_RET = 0x00                            # WIN_BASE, the word both CALLs push
WIN_ARG = 0x04                                 # WIN_BASE + 0x4, the PUSH EDI record
WIN_SAVED_EDI = 0x08                           # WIN_BASE + 0x8
WIN_SAVED_ESI = 0x0C                           # WIN_BASE + 0xc
WIN_SAVED_EBP = 0x10                           # WIN_BASE + 0x10, [EBP]
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")


def pattern(size, seed):
    """Deterministic non-zero bytes, so a missed write shows up."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return struct.pack("<I", value & MASK)


def incoming_of(seed, key):
    """The registers the entry sees. `EBX` carries the hash."""
    low = seed & 0xFFFF
    return {"eax": 0x1A000000 + low, "ebx": key, "ecx": 0x3C000000 + low,
            "edx": 0x4D000000 + low, "esi": 0x5E000000 + low,
            "edi": 0x6F000000 + low, "ebp": 0x7FFE0000 + low}


def chain_keys(key, length, match_index):
    """The key word of each block: the key where the case puts the match, a
    decoy equal to the bucket at another slot, and a filler that equals neither."""
    keys = [key ^ 0x5A5A5A5A] * length
    if match_index >= 0:
        keys[match_index] = key
    decoy = key & BUCKET_MASK
    if length >= 2 and decoy != key:
        spot = 0 if match_index != 0 else length - 1
        keys[spot] = decoy
    return keys


def chain_decoy_index(key, length, match_index):
    """Where the decoy sits, or -1 when the chain carries none."""
    if length >= 2 and (key & BUCKET_MASK) != key:
        return 0 if match_index != 0 else length - 1
    return -1


def chain_bytes(keys):
    """The blocks as the case lays them: the link, then the key word."""
    out = bytearray()
    for index, key in enumerate(keys):
        nxt = CHAIN + (index + 1) * NODE_SIZE if index + 1 < len(keys) else 0
        out += dword(nxt) + dword(key)
    return bytes(out)


def model(case, mutation=None):
    """What the entry should leave: the calls it makes, the seven registers,
    `ESP`, the stack window, the blocks, the lock record, the head table, the
    index-out cell, the words above the entry and the guard."""
    key, match_index, length, release_flag, seed = case
    incoming = incoming_of(seed, key)

    bucket = key & BUCKET_MASK
    if mutation == "bucket_is_the_high_byte":
        bucket = (key >> 24) & MASK
    stride = RECORD_WRONG_STRIDE if mutation == "record_stride_is_wrong" else RECORD_SIZE
    record = LOCK_TABLE + bucket * stride

    keys = chain_keys(key, length, match_index)
    stop = match_index
    if mutation == "match_ignores_the_key":
        stop = -1
    elif mutation == "match_compares_the_bucket":
        stop = chain_decoy_index(key, length, match_index)
    elif mutation == "walk_stops_at_the_first_node":
        stop = 0 if length else -1
    found = stop >= 0

    leaves = (not found) and release_flag != 0
    if mutation == "leave_runs_when_the_flag_is_zero":
        leaves = not found
    elif mutation == "leave_skipped_when_the_flag_is_set":
        leaves = False
    elif mutation == "leave_runs_on_the_match_path":
        leaves = found or ((not found) and release_flag != 0)
    elif mutation == "release_flag_test_is_one":
        leaves = (not found) and release_flag == 1

    calls = []
    if mutation != "enter_call_missing":
        calls.append(("enter", LOCK_TABLE if mutation == "enter_argument_is_not_the_record"
                      else record))
    if leaves and mutation != "leave_call_missing":
        calls.append(("leave", LOCK_TABLE if mutation == "leave_argument_is_not_the_record"
                      else record, bucket))

    esp = ESP_AFTER_RET
    if mutation == "enter_takes_no_word":
        esp -= 4
    if mutation == "leave_takes_no_word":
        esp -= 4
    if mutation == "ret_does_not_pop_the_words":
        esp = ENTRY_ESP + 4
    if mutation == "ret_pops_one_word":
        esp = ENTRY_ESP + 8

    win = bytearray(pattern(WIN_SIZE, seed))
    if mutation != "enter_call_missing":
        win[WIN_CALL_RET:WIN_CALL_RET + 4] = dword(
            ENTER_RETURN_WRONG if mutation == "enter_return_address_is_wrong" else ENTER_RETURN)
    if leaves:
        win[WIN_CALL_RET:WIN_CALL_RET + 4] = dword(
            LEAVE_RETURN_WRONG if mutation == "leave_return_address_is_wrong" else LEAVE_RETURN)
    win[WIN_ARG:WIN_ARG + 4] = dword(record)
    win[WIN_SAVED_EDI:WIN_SAVED_EDI + 4] = dword(incoming["edi"])
    win[WIN_SAVED_ESI:WIN_SAVED_ESI + 4] = dword(incoming["esi"])
    win[WIN_SAVED_EBP:WIN_SAVED_EBP + 4] = dword(incoming["ebp"])

    eax = 0
    if found:
        eax = CHAIN + stop * NODE_SIZE
        if mutation == "found_returns_zero":
            eax = 0
        elif mutation == "found_returns_the_head":
            eax = CHAIN
        elif mutation == "found_returns_the_next":
            eax = CHAIN + (stop + 1) * NODE_SIZE if stop + 1 < length else 0
    elif mutation == "miss_returns_the_bucket":
        eax = bucket
    elif mutation == "miss_returns_the_first_node":
        eax = CHAIN

    registers = {"eax": eax, "ebx": key,
                 "ecx": INDEX_CELL if leaves else incoming["ecx"],
                 "edx": incoming["edx"], "esi": incoming["esi"],
                 "edi": incoming["edi"], "ebp": incoming["ebp"]}
    if mutation == "ebx_is_cleared":
        registers["ebx"] = 0
    if mutation == "ecx_is_cleared":
        registers["ecx"] = 0
    if mutation == "edx_is_cleared":
        registers["edx"] = 0
    if mutation == "esi_is_the_bucket":
        registers["esi"] = bucket
    if mutation == "edi_is_the_record":
        registers["edi"] = record
    if mutation == "ebp_is_the_frame":
        registers["ebp"] = ENTRY_ESP - 4

    index_words = bytearray(pattern(INDEX_WORDS_SIZE, seed))
    off = 4 if mutation == "index_out_offset_is_wrong" else 0
    if mutation != "index_out_missing":
        index_words[off:off + 4] = dword(
            key if mutation == "index_out_is_not_the_bucket" else bucket)
    if leaves and mutation != "miss_does_not_set_minus_one":
        index_words[off:off + 4] = dword(
            0 if mutation == "minus_one_is_not_minus_one" else MASK)

    nodes = chain_bytes(keys)
    if mutation == "chain_next_is_rewritten":
        nodes = b"".join(dword(0) + dword(word) for word in keys)

    lock = bytearray(pattern(RECORD_SIZE, seed))
    if mutation == "lock_record_written":
        lock[0:4] = dword(0)

    heads = bytearray(pattern(HEAD_SIZE, seed))
    slot = bucket * 4
    heads[slot:slot + 4] = dword(CHAIN if length else 0)
    if mutation == "head_table_is_written":
        heads[slot:slot + 4] = dword(0)

    above = bytearray(dword(emu.RET_MAGIC))
    above += dword(0 if mutation == "stack_words_are_cleared" else INDEX_CELL)
    above += dword(0 if mutation == "stack_words_are_cleared" else release_flag)

    return {"calls": tuple(calls), "registers": registers, "esp": esp,
            "win": bytes(win), "nodes": nodes, "lock": bytes(lock),
            "heads": bytes(heads), "index_words": bytes(index_words),
            "guard": pattern(GUARD_SIZE, seed), "above": bytes(above)}


MUTATIONS = ("enter_call_missing", "enter_argument_is_not_the_record",
             "enter_takes_no_word", "enter_return_address_is_wrong",
             "leave_call_missing", "leave_argument_is_not_the_record",
             "leave_takes_no_word", "leave_return_address_is_wrong",
             "leave_runs_when_the_flag_is_zero",
             "leave_skipped_when_the_flag_is_set", "leave_runs_on_the_match_path",
             "release_flag_test_is_one", "index_out_missing",
             "index_out_offset_is_wrong", "index_out_is_not_the_bucket",
             "miss_does_not_set_minus_one", "minus_one_is_not_minus_one",
             "bucket_is_the_high_byte", "record_stride_is_wrong",
             "head_table_is_written", "match_ignores_the_key",
             "match_compares_the_bucket", "walk_stops_at_the_first_node",
             "found_returns_zero", "found_returns_the_head",
             "found_returns_the_next", "miss_returns_the_bucket",
             "miss_returns_the_first_node", "ebx_is_cleared", "ecx_is_cleared",
             "edx_is_cleared", "esi_is_the_bucket", "edi_is_the_record",
             "ebp_is_the_frame", "ret_does_not_pop_the_words",
             "ret_pops_one_word", "stack_words_are_cleared",
             "lock_record_written", "chain_next_is_rewritten")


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
    "55",                                     # PUSH EBP
    "8bec",                                   # MOV EBP,ESP
    "56",                                     # PUSH ESI
    "0fb6f3",                                 # MOVZX ESI,BL
    "57",                                     # PUSH EDI
    "8d0476",                                 # LEA EAX,[ESI + ESI*0x2]
    "8d3cc5c06c7700",                         # LEA EDI,[EAX*0x8 + 0x776cc0]
    "57",                                     # PUSH EDI
    "ff1518c26c00",                           # CALL dword ptr [0x006cc218]
    "8b4508",                                 # MOV EAX,dword ptr [EBP + 0x8]
    "8930",                                   # MOV dword ptr [EAX],ESI
    "8b04b5b8687700",                         # MOV EAX,dword ptr [ESI*0x4 + 0x7768b8]
    "85c0",                                   # TEST EAX,EAX
    "7412",                                   # JZ 0x0041177b
    "8da42400000000",                         # LEA ESP,[ESP]
    "395804",                                 # CMP dword ptr [EAX + 0x4],EBX
    "741e",                                   # JZ 0x00411793
    "8b00",                                   # MOV EAX,dword ptr [EAX]
    "85c0",                                   # TEST EAX,EAX
    "75f5",                                   # JNZ 0x00411770
    "837d0c00",                               # CMP dword ptr [EBP + 0xc],0x0
    "7410",                                   # JZ 0x00411791
    "57",                                     # PUSH EDI
    "ff1514c26c00",                           # CALL dword ptr [0x006cc214]
    "8b4d08",                                 # MOV ECX,dword ptr [EBP + 0x8]
    "c701ffffffff",                           # MOV dword ptr [ECX],0xffffffff
    "33c0",                                   # XOR EAX,EAX
    "5f",                                     # POP EDI
    "5e",                                     # POP ESI
    "5d",                                     # POP EBP
    "c20800",                                 # RET 0x8
)))
assert len(STOCK) == 0x411799 - FUNC, f"STOCK is {len(STOCK)} bytes"


class Rig:
    """One emulator running the entry with the two imports answered from stand-in
    slots, and the blocks, the head table, the lock record, the index-out cell and
    the guard the case seeds."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        if bytes(machine.read(FUNC, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} does not carry the {len(STOCK)} body "
                             f"bytes the oracle rebuilds")
        self.calls = []
        stands = (emu.STUB + 16 * (len(machine.slots) + 1),
                  emu.STUB + 16 * (len(machine.slots) + 2))
        machine.slots[stands[0]] = ("EnterCriticalSection", self.on_enter)
        machine.slots[stands[1]] = ("LeaveCriticalSection", self.on_leave)
        machine.w32(ENTER_IMPORT, stands[0])
        machine.w32(LEAVE_IMPORT, stands[1])

    def on_enter(self, current):
        """EnterCriticalSection: the lock record on the stack."""
        self.calls.append(("enter", current.arg(0)))
        return (0, 1)

    def on_leave(self, current):
        """LeaveCriticalSection: the record on the stack and the index-out cell."""
        self.calls.append(("leave", current.arg(0), current.r32(INDEX_CELL)))
        return (0, 1)

    def run(self, case):
        """(the key, the match slot, the chain length, the release flag, the seed)."""
        key, match_index, length, release_flag, seed = case
        machine = self.machine
        mu = machine.mu
        self.calls = []
        mu.mem_write(CHAIN, chain_bytes(chain_keys(key, length, match_index)))
        mu.mem_write(GUARD, pattern(GUARD_SIZE, seed))
        mu.mem_write(INDEX_CELL, pattern(INDEX_WORDS_SIZE, seed))
        lock_at = LOCK_TABLE + (key & BUCKET_MASK) * RECORD_SIZE
        mu.mem_write(lock_at, pattern(RECORD_SIZE, seed))
        mu.mem_write(HEAD_TABLE, pattern(HEAD_SIZE, seed))
        machine.w32(HEAD_TABLE + (key & BUCKET_MASK) * 4, CHAIN if length else 0)
        machine.call(FUNC, INDEX_CELL, release_flag, limit=CALL_LIMIT,
                     regs=dict(incoming_of(seed, key)))
        return {"calls": tuple(self.calls), "ended": "return",
                "registers": dict((name, mu.reg_read(REGISTER[name]))
                                  for name in REGISTERS),
                "esp": mu.reg_read(UC_X86_REG_ESP),
                "win": bytes(mu.mem_read(WIN_BASE, WIN_SIZE)),
                "nodes": bytes(mu.mem_read(CHAIN, length * NODE_SIZE)),
                "lock": bytes(mu.mem_read(lock_at, RECORD_SIZE)),
                "heads": bytes(mu.mem_read(HEAD_TABLE, HEAD_SIZE)),
                "index_words": bytes(mu.mem_read(INDEX_CELL, INDEX_WORDS_SIZE)),
                "guard": bytes(mu.mem_read(GUARD, GUARD_SIZE)),
                "above": bytes(mu.mem_read(ENTRY_ESP, 12))}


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
        want = model(case, mutation)
        for key in want:
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} key=0x{case[0]:08x} "
                        f"match={case[1]} len={case[2]} flag={case[3]} "
                        f"{key}: {describe(key, got[key], want[key])}")
        eip = rig.machine.mu.reg_read(UC_X86_REG_EIP)
        if eip != emu.RET_MAGIC:
            return (f"case {number} FUN_{FUNC:08x} did not return: "
                    f"eip=0x{eip:08x}")
    return None


def fixed_cases():
    """Six shapes: a match at the head, a match deeper in, a miss that leaves the
    section, a miss on an empty chain with the flag clear, a miss with the
    flag clear on a two-block chain, and a miss with the flag at 2 (so a
    `== 1` test differs from `!= 0`)."""
    return [(0x2A310011, 0, 1, 1, 3), (0x4B7C0022, 2, 4, 1, 5),
            (0x13F50033, -1, 3, 1, 7), (0x6D900044, -1, 0, 0, 11),
            (0x7E120055, -1, 2, 0, 13), (0x7E120066, -1, 2, 2, 17)]


def random_case(rng):
    """The key, where the match sits, the chain length, the release flag and the
    seed."""
    length = rng.choice((0, 1, 2, 3, 5))
    if length == 0:
        match_index = -1
    else:
        match_index = rng.choice(list(range(length)) + [-1])
    key = rng.getrandbits(24) | (rng.getrandbits(8) << 24)
    release_flag = rng.choice((0, 1, 2, 0x80, rng.getrandbits(32)))
    return (key, match_index, length, release_flag, rng.getrandbits(24))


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