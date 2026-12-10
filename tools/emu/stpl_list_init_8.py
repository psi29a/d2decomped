# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_0060f070 of game.exe 1.14d, the stpl.h list init that reads its offset
through a pointer, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python stpl_list_init_8.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0060f070

`FUN_0060f070` is 39 bytes. `DumpBytes 0x60f070 0x60f098 40` on 2026-12-10:

    0060f070: 55 8b ec 8b c1 8b 4d 08 8d 50 04 c7 02 00 00 00 00 c7 42 04 00
    0060f080: 00 00 00 8b 09 89 12 f7 d2 89 08 89 50 08 5d c2 04 00 cc

    0060f070  PUSH EBP
    0060f071  MOV EBP,ESP
    0060f073  MOV EAX,ECX                       ; the header
    0060f075  MOV ECX,dword ptr [EBP + 0x8]     ; a pointer to the offset
    0060f078  LEA EDX,[EAX + 0x4]
    0060f07b  MOV dword ptr [EDX],0x0           ; dead, rewritten two lines below
    0060f081  MOV dword ptr [EDX + 0x4],0x0     ; dead, rewritten two lines below
    0060f088  MOV ECX,dword ptr [ECX]           ; the offset
    0060f08a  MOV dword ptr [EDX],EDX           ; +4 takes its own address
    0060f08c  NOT EDX
    0060f08e  MOV dword ptr [EAX],ECX           ; +0 takes the offset
    0060f090  MOV dword ptr [EAX + 0x8],EDX     ; +8 takes the complement
    0060f093  POP EBP
    0060f094  RET 0x4

So fastcall: `ECX` a list header and one stack word, a pointer to the offset.
The two zero stores are dead, each word is overwritten before the return, so
the model claims the three final words and nothing about the zeroing: `+0` the
offset read through the pointer, `+4` the address of `+4` and `+8` the
complement of that address. At the return `EAX` still holds the header, `ECX`
the offset and `EDX` the complement, while `EBX`, `ESI` and `EDI` pass through.

`DumpBytes 0x60ed00 0x60ed28 40` on 2026-12-10 shows the same 39 bytes at
`FUN_0060ed00` (`stpl_list_init_7`, unnamed-frontier.md), and
`DumpBytes 0x60e9b0 0x60e9d8 40` on 2026-12-10 the same 39 bytes at
`FUN_0060e9b0` (`stpl_list_init_5`) and `FUN_0060e9e0` (`stpl_list_init_6`),
documented in h-lists.md and named there as copies of `stpl_list_init`.
`XrefsTo 0x60f070` on 2026-12-10 lists no reference, and the gap map names no
module for this address.

The oracle runs each case once. Observables: the 0x20 bytes of the header, the
registers at the return and the stack windows under and above the entry `ESP`.
`--mutation-check` plants one defect at a time in the model: the writes
(`header_not_written`, `offset_field_wrong`, `prev_link_not_set`,
`prev_link_is_header`, `prev_link_offset_wrong`, `next_not_set`,
`next_is_plain`, `next_is_complement_of_header`, `next_is_complement_of_zero`,
`next_offset_wrong`), the offset load (`offset_from_other_word`), the registers
(`eax_is_incoming`, `ecx_is_pointer`, `edx_is_offset`, `edx_is_link`,
`ebx_clobbered`, `esi_clobbered`, `edi_clobbered`, `ebp_not_restored`), the
memory (`list_window_written`, `below_written`, `above_written`,
`saved_ebp_missing`) and an `ESP` off by four or by eight.

`d2d` has no counterpart of this init (not compared).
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

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x0060F070
NAME = "stpl_list_init_8"
LIST = emu.HEAP + 0xA000                   # the header ECX names
WORD = emu.HEAP + 0xB000                   # the two words the pointer names
LIST_WINDOW = 0x20
DECOY = 0x5A5A                             # xor that turns one word into the other
PREV = 0x04                                # the terminator's previous-link word
NEXT = 0x08                                # the terminator's next-node word
STOCK = ((FUNC, "558bec8bc18b4d088d5004c70200000000c74204000000008b098912f7d2"
                 "89088950085dc20400", "body"),)
M32 = 0xFFFFFFFF
CALL_LIMIT = 1000
STACK_WINDOW = 0x20
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 8                    # one stack word on entry
ESP_AFTER_RET = ENTRY_ESP + 8              # the return word, then RET 0x4
INITIAL = 0x55660000                       # what the header's +0 starts holding
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")


def pattern(size, seed):
    """A block with no zero byte in it, so a stored 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return struct.pack("<I", value & M32)


def incoming_of(seed):
    """The registers the thunk is entered with; ECX is the header and the rest
    one distinct value each so a dropped one shows."""
    low = seed & 0xFFFF
    return {"eax": 0x1A000000 + low, "ebx": 0x2B000000 + low, "ecx": LIST,
            "edx": 0x4D000000 + low, "esi": 0x5E000000 + low,
            "edi": 0x6F000000 + low, "ebp": 0x7FFE0000 + low}


def words_of(seed, shift):
    """(named, other): the dword the pushed pointer addresses and the one
    beside it, the block always holding `first` at +0 and `first ^ DECOY` at
    +4, so shift 0 names the first and shift 4 the second."""
    first = 0x10 + (seed & 0x3F)
    second = first ^ DECOY
    return (first, second) if shift == 0 else (second, first)


def word_block(seed):
    """The 8 bytes at WORD as they go in."""
    (first, second) = words_of(seed, 0)
    return dword(first) + dword(second)


def offset_read(seed, shift, mutation):
    """The dword the offset comes from: the word the pointer names, or the
    other one when the model plants the wrong word."""
    (named, other) = words_of(seed, shift)
    return other if mutation == "offset_from_other_word" else named


def link_of(mutation):
    """The address the +4 word takes."""
    link = LIST + PREV
    if mutation == "prev_link_is_header":
        link = LIST
    if mutation == "prev_link_offset_wrong":
        link = LIST + NEXT
    return link


def next_of(link, mutation):
    """The +8 word: the complement of +4 unless the model plants a defect."""
    if mutation == "next_is_complement_of_header":
        return (~LIST) & M32
    if mutation == "next_is_complement_of_zero":
        return (~0) & M32
    if mutation == "next_is_plain":
        return link
    if mutation == "next_offset_wrong":
        return (~(LIST + NEXT)) & M32
    return (~link) & M32


def list_of(seed, shift):
    """The 0x20 bytes of the header as they go in: the three words the reset
    replaces filled with junk, the rest a pattern."""
    (_, other) = words_of(seed, shift)
    block = bytearray(pattern(LIST_WINDOW, seed))
    block[0:4] = dword(INITIAL + (seed & 0xFFFF))
    block[PREV:PREV + 4] = dword(0x77880000 + (seed & 0xFFFF))
    block[NEXT:NEXT + 4] = dword(other)
    return bytes(block)


def list_after(seed, shift, mutation):
    """The 0x20 bytes of the header after the run."""
    if mutation == "list_window_written":
        return pattern(LIST_WINDOW, seed)
    block = bytearray(list_of(seed, shift))
    if mutation == "header_not_written":
        return bytes(block)
    link = link_of(mutation)
    offset = offset_read(seed, shift, mutation)
    at = NEXT if mutation == "offset_field_wrong" else 0
    block[at:at + 4] = dword(offset)
    if mutation != "prev_link_not_set":
        block[PREV:PREV + 4] = dword(link)
    if mutation != "next_not_set":
        block[NEXT:NEXT + 4] = dword(next_of(link, mutation))
    return bytes(block)


def registers_of(seed, shift, mutation):
    """The seven registers at the return."""
    incoming = incoming_of(seed)
    registers = {name: incoming[name] for name in REGISTERS}
    link = link_of(mutation)
    offset = offset_read(seed, shift, mutation)
    if mutation == "eax_is_incoming":
        registers["eax"] = incoming["eax"]
    else:
        registers["eax"] = LIST
    if mutation == "ecx_is_pointer":
        registers["ecx"] = WORD + shift
    else:
        registers["ecx"] = offset
    if mutation == "edx_is_offset":
        registers["edx"] = offset
    elif mutation == "edx_is_link":
        registers["edx"] = link
    else:
        registers["edx"] = next_of(link, mutation)
    if mutation == "ebx_clobbered":
        registers["ebx"] = 0
    if mutation == "esi_clobbered":
        registers["esi"] = 0
    if mutation == "edi_clobbered":
        registers["edi"] = 0
    if mutation == "ebp_not_restored":
        registers["ebp"] = 0
    return registers


def windows_of(seed, shift, mutation):
    """The 0x20 bytes under and above the entry ESP: the saved EBP and the
    pushed pointer are the only words the call writes there."""
    incoming = incoming_of(seed)
    below = bytearray(pattern(STACK_WINDOW, seed))
    below[28:32] = dword(incoming["ebp"])
    if mutation == "saved_ebp_missing":
        below[28:32] = pattern(STACK_WINDOW, seed)[28:32]
    below = bytes(below)
    above = dword(emu.RET_MAGIC) + dword(WORD + shift) \
        + pattern(STACK_WINDOW, seed)[8:]
    if mutation == "below_written":
        below = dword(0) + below[4:]
    if mutation == "above_written":
        above = dword(0) + above[4:]
    return (below, above)


def fixed_cases():
    """(seed, shift): five entry states, the pointer naming each word in turn."""
    return ((0, 0), (1, 4), (2, 0), (3, 4), (4, 0))


def random_case(rng):
    """A seed and a pointer position of its own."""
    return (rng.getrandbits(24), rng.getrandbits(1) * 4)


def model(case, mutation):
    """What the thunk should do, from the disassembly and the case inputs only:
    store the offset read through the pointer and reset the terminator."""
    (seed, shift) = case
    registers = registers_of(seed, shift, mutation)
    (below, above) = windows_of(seed, shift, mutation)
    esp = ESP_AFTER_RET
    if mutation == "esp_off_by_four":
        esp = ENTRY_ESP + 4
    if mutation == "esp_off_by_eight":
        esp = ENTRY_ESP
    return {"list": list_after(seed, shift, mutation), "esp": esp,
            "below": below, "above": above, **registers}


OBSERVABLES = ("list", "esp", "below", "above",
               "eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")

MUTATIONS = ("header_not_written", "offset_field_wrong", "offset_from_other_word",
             "prev_link_not_set", "prev_link_is_header", "prev_link_offset_wrong",
             "next_not_set", "next_is_plain", "next_is_complement_of_header",
             "next_is_complement_of_zero", "next_offset_wrong", "eax_is_incoming",
             "ecx_is_pointer", "edx_is_offset", "edx_is_link", "ebx_clobbered",
             "esi_clobbered", "edi_clobbered", "ebp_not_restored",
             "list_window_written", "below_written", "above_written",
             "saved_ebp_missing", "esp_off_by_four", "esp_off_by_eight")


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if key in ("below", "above", "list"):
        for i in range(min(len(got), len(want))):
            if got[i] != want[i]:
                return (f"first difference at +0x{i:x}: got=0x{got[i]:02x} "
                        f"want=0x{want[i]:02x} (length {len(got)}/{len(want)})")
        return f"length got={len(got)} want={len(want)}"
    if isinstance(got, int) and isinstance(want, int):
        return f"got=0x{got:08x} want=0x{want:08x}"
    return f"got={got!r} want={want!r}"


class Rig:
    """One emulator with the thunk loaded; each case refills the windows."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        for at, stock, what in STOCK:
            want = bytes.fromhex(stock)
            if bytes(machine.read(at, len(want))) != want:
                raise SystemExit(f"FUN_{FUNC:08x} does not carry the {len(want)} "
                                 f"{what} bytes the oracle rebuilds")

    def run(self, case):
        """(seed, shift): run the thunk and read back what it left."""
        (seed, shift) = case
        machine = self.machine
        mu = machine.mu
        incoming = incoming_of(seed)
        mu.mem_write(LIST, list_of(seed, shift))
        mu.mem_write(WORD, word_block(seed))
        mu.mem_write(ENTRY_ESP - STACK_WINDOW, pattern(STACK_WINDOW, seed))
        mu.mem_write(ENTRY_ESP, pattern(STACK_WINDOW, seed))
        machine.call(FUNC, WORD + shift, ecx=LIST, limit=CALL_LIMIT,
                     regs=dict((name, incoming[name]) for name in REGISTERS))
        result = {"list": bytes(mu.mem_read(LIST, LIST_WINDOW)),
                  "esp": mu.reg_read(UC_X86_REG_ESP),
                  "eip": mu.reg_read(UC_X86_REG_EIP),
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
        for key in OBSERVABLES:
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} seed=0x{case[0]:08x} {key}: "
                        f"{describe(key, got[key], want[key])}")
        if got["eip"] != emu.RET_MAGIC:
            return f"case {number} FUN_{FUNC:08x} did not return: eip={got['eip']:08x}"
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
    print(f"ok: {args.count} cases for FUN_{FUNC:08x} {NAME} ({fixed} of them fixed)")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(exe, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())