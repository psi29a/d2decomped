# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_0047f950 of game.exe 1.14d, the NGIS header check that copies the header dword
through storm_mem_copy_memcpy, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python strong_sig_header_copy_check.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0047f950

`FUN_0047f950` (`0x47f950..0x47f989`, 58 bytes, `DumpBytes 0x47f950 0x47f98a 0x3a`,
2026-12-08):

    0047f950  PUSH EBP                       ; 55                 the caller's EBP, kept in the frame
    0047f951  MOV EBP,ESP                    ; 8b ec
    0047f953  MOV EAX,EDX                    ; 8b c2             the high bound
    0047f955  SUB EAX,ECX                    ; 2b c1             less the low bound
    0047f957  ADD EAX,-0x4                   ; 83 c0 fc          the offset of the header dword
    0047f95a  ADD ECX,0x4                    ; 83 c1 04
    0047f95d  CMP EDX,ECX                    ; 3b d1
    0047f95f  MOV dword ptr [ESI],EAX        ; 89 06             the offset, before any test
    0047f961  JC 0x0047f984                  ; 72 21             EDX below ECX + 4, unsigned
    0047f963  MOV ECX,dword ptr [EBP + 0x8]  ; 8b 4d 08          the buffer base, the argument
    0047f966  PUSH 0x4                       ; 6a 04             the size
    0047f968  ADD EAX,ECX                    ; 03 c1             base + offset
    0047f96a  PUSH EAX                       ; 50                the source
    0047f96b  LEA EDX,[EBP + 0x8]            ; 8d 55 08          the address of the argument slot
    0047f96e  PUSH EDX                       ; 52                the destination
    0047f96f  CALL 0x0041d2a0                ; e8 2c d9 f9 ff    storm_mem_copy_memcpy
    0047f974  XOR EAX,EAX                    ; 33 c0
    0047f976  CMP dword ptr [EBP + 0x8],0x5349474e ; 81 7d 08 4e 47 49 53
    0047f97d  SETZ AL                        ; 0f 94 c0
    0047f980  POP EBP                        ; 5d
    0047f981  RET 0x4                        ; c2 04 00          the argument, cleaned here
    0047f984  XOR EAX,EAX                    ; 33 c0             the short path of the JC
    0047f986  POP EBP                        ; 5d
    0047f987  RET 0x4                        ; c2 04 00

`ECX` is the low bound, `EDX` the high bound and `ESI` a pointer that takes the offset
`EDX - ECX - 4` (u32 wrap) -- written by `MOV dword ptr [ESI],EAX` before the branch,
so on both paths. The stack argument at `[EBP + 8]` is the buffer base, and
`ADD ECX,0x4` / `CMP EDX,ECX` / `JC` is an unsigned range test: when `EDX` is below
`ECX + 4` the function returns 0 without the copy and without the comparison. On the
other path the base goes into `ECX`, the three words `4`, `base + offset` and
`LEA EDX,[EBP + 8]` are pushed in that order and `FUN_0041d2a0` --
`storm_mem_copy_memcpy(dst, src, size)`, names.tsv 0041d2a0, which `Disasm 0x41d2a0
0x41d2c0` on 2026-12-08 reads as a frame that ends on `RET 0xc` at 0x41d2b8 -- runs
with the destination last pushed, so it takes dst = the address of the argument slot,
src = `base + offset` and size 4, and the callee cleans its three words. The copy
therefore writes the header dword back into the caller's argument slot, which the
`CMP dword ptr [EBP + 0x8],0x5349474e` at 0x47f976 then reads: the return value is 1
when those four bytes are `4e 47 49 53` (the `NGIS` id, `MPQ_STRONG_SIGNATURE_ID`)
and 0 otherwise. `EAX` is 0 or 1 from `SETZ AL`, the callee's answer is dropped by
`XOR EAX,EAX`; on the short path `ECX` holds `(low + 4) & MASK`, the `ADD ECX,0x4`
at 0x47f95a having run before the branch, and on the copy path it holds the base, `EDX` the slot address `LEA EDX,[EBP + 0x8]` leaves on the copy path
and the high bound on the short path. `POP EBP` and `RET 0x4` leave the entry ESP + 8
and `ESI`, `EBX`, `EDI` and `EBP` come back as they went in.

The twin is `strong_sig_header_check` (`FUN_0041d340`, [source-ssignature.md]
(source-ssignature.md)), which reads `[a0 + *ESI]` in place and shares its failure
label between the two tests; this one copies through the callee and computes the flag
with `SETZ` on the copy path only. `XrefsTo 0x47f950` (2026-12-08) lists no
reference, and `build/gaps/functions.tsv` (2026-12-08) counts 0 callers and 1 callee;
its neighbours in the image are `rc4_crypt` (`FUN_0047f8c0`) below and `warden_digest`
(`FUN_0047f990`) above.

Watched memory is the 0x20 bytes of stack below the entry ESP (the saved `EBP` at
+0x1c, then on the copy path the three pushed words `4`, `base + offset` and the slot
address at +0x18, +0x14 and +0x10 and the return word `0x47f974` of the `CALL` at
+0xc, those four words keeping the pattern when the `JC` takes the short path), the
0x40 bytes at and above the entry ESP (the return word `emu.call` pushed at the entry
word, the argument slot at the word above it -- the base until the copy overwrites it
--, with the words above as decoys), the 0x20 bytes of the count slot `ESI` names
(its first dword takes the offset, the rest keeps the pattern), the whole 0x4000-byte
block that holds the buffer, so a copy of the wrong size or at the wrong address
shows, the registers, the `ESP` after the `RET 0x4`, `EIP == emu.RET_MAGIC` and the
copy event (the `ESP` against the entry `ESP`, the return word it reads, and the three
arguments the hook reads from the emulated stack). The block is filled with a pattern
with no zero byte and each case carries the four bytes the source dword holds, so a
dropped copy, a copy at the wrong address, a wrong size and a comparison against the
reversed id all differ; the case also draws the two bounds on both sides of the range
test and around the `ADD ECX,0x4` wrap.

`--mutation-check` plants one defect at a time in the model: the copy (`copy_skipped`,
`copy_esp_is_zero`, `dst_is_the_buffer_base`, `src_is_the_base`, `size_is_one`,
`arguments_swapped`), the range test and the offset (`range_test_is_signed`,
`range_test_off_by_one`, `count_not_written_on_the_fail_path`, `count_is_the_length`),
the argument slot (`slot_keeps_the_base`, `slot_takes_the_offset`, `copy_size_is_two`),
the flag (`flag_is_the_range_test`, `flag_is_one_on_the_fail_path`,
`magic_is_the_reversed_id`), the registers (`eax_is_incoming`, `ecx_after_is_the_low_bound`,
`esi_not_kept`, `ebp_not_kept`, `ebx_is_zero`, `edi_not_kept`, `edx_not_kept`,
`edx_keeps_the_high_bound`), the
frame (`saved_ebp_missing`, `call_return_word_missing`, `return_word_missing`,
`pushed_size_missing`, `pushed_src_missing`, `pushed_dst_missing`,
`frame_site_is_the_callee`), the `ESP` (`esp_off_by_four`, `callee_does_not_clean`) and
the sentinels (`count_band_written`, `block_written`, `above_band_written`).

`d2d` has no counterpart of this function (not compared).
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

FUNC = 0x47F950
NAME = "strong_sig_header_copy_check"
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
STOCK = bytes.fromhex("558bec8bc22bc183c0fc83c1043bd1890672218b4d086a0403c1508d550852"
                      "e82cd9f9ff33c0817d084e4749530f94c05dc2040033c05dc20400")
COPY = 0x41D2A0                     # storm_mem_copy_memcpy(dst, src, size), RET 0xc
COPY_STACK = 3                      # the three words its RET 0xc leaves for the caller
MAGIC = 0x5349474E                  # the CMP immediate at 0x47f976: 4e 47 49 53, "NGIS"
MAGIC_BYTES = struct.pack("<I", MAGIC)
MAGIC_REVERSED = struct.unpack("<I", b"SIGN")[0]   # what a reversed-id test would take
BLOCK_SIZE = 0x4000
BASE_IN_BLOCK = 0x2000              # where the buffer base sits in the block
COUNT_SIZE = 0x20                   # the dword ESI names, and the bytes that must not move
MASK = 0xFFFFFFFF
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000     # where emu.Emu.call starts
ENTRY_ESP = SP_INIT - 8             # emu.call pushes RET_MAGIC and the one argument
ENTRY_EBP = ENTRY_ESP - 4           # PUSH EBP
ARG_SLOT = ENTRY_EBP + 8            # the argument word, [EBP + 8], what the copy writes
ESP_AFTER_RET = ENTRY_ESP + 8       # the RET 0x4 over the return word and the argument
BELOW, ABOVE = 0x20, 0x40           # the stack bands below and at/above the entry ESP
OFF_SAVED_EBP = BELOW - 4
OFF_SIZE, OFF_SRC, OFF_DST = BELOW - 8, BELOW - 12, BELOW - 16
OFF_SITE = BELOW - 20                # the return word the CALL pushes, under the three words
SITE = FUNC + 0x24                  # 0x47f974, the return word the CALL pushes
COPY_DELTA = -20                    # the ESP against the entry ESP when the hook runs
CLOBBER = 0x7A061C                  # what a callee could leave in a register it keeps
SOURCES = (MAGIC_BYTES, b"\x00\x00\x00\x00", b"\x11\x22\x33\x44", b"\xde\xad\xbe\xef",
           b"SIGN", b"\xff\xff\xff\xff")
PAIRS = ((0, 3, MAGIC_BYTES),               # below the test: offset wraps, no copy
         (0, 4, MAGIC_BYTES),               # high == low + 4: offset 0, the src is the base
         (0, 5, b"\x11\x22\x33\x44"),       # offset 1, not the id
         (5, 8, MAGIC_BYTES),               # high == low + 3: below the test
         (5, 9, MAGIC_BYTES),               # high == low + 4 again, offset 0
         (0, 0xFFFFFFFF, MAGIC_BYTES),      # offset 0xfffffffb, the src below the base
         (0xFFFFFFFC, 0xFFFFFFFF, b"\xde\xad\xbe\xef"),   # ADD ECX,0x4 wraps to 0
         (0x1000, 0x1000, MAGIC_BYTES),     # high below low + 4: no copy
         (0x2000, 0x4000, b"\x00\x00\x00\x00"))   # position 0x3ffc in the block (offset 0x1ffc from BASE_IN_BLOCK 0x2000), the last dword
CALL_LIMIT = 100000


def pattern(size, seed):
    """A block with no zero byte in it, so a stored 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return struct.pack("<I", value & MASK)


def signed(value):
    return value - 0x100000000 if value >> 31 else value


def offset_of(low, high):
    """EDX - ECX - 4, the dword MOV [ESI],EAX stores, u32 wrap."""
    return (high - low - 4) & MASK


def copies(low, high, mutation=None):
    """Whether the JC at 0x47f961 falls through: EDX against ECX + 4, unsigned."""
    limit = (low + 4) & MASK
    if mutation == "range_test_is_signed":
        return signed(high) >= signed(limit)
    if mutation == "range_test_off_by_one":
        return high > limit
    return high >= limit


def block_image(source, offset, placed, mutation=""):
    """The block as the case leaves it: the pattern with the case's four source bytes at
    the address the copy reads when one runs, the position wrapping with the 32-bit
    address. The short path of the JC reads nothing, so its block keeps the pattern."""
    data = bytearray(pattern(BLOCK_SIZE, 3))
    if placed:
        at = (BASE_IN_BLOCK + offset) & MASK
        data[at:at + 4] = source
    if mutation == "block_written":
        data[BASE_IN_BLOCK + 0x40:BASE_IN_BLOCK + 0x41] = b"\x00"
    return bytes(data)


def slot_after(rig_base, offset, source, mutation=""):
    """The dword the argument slot holds after the call: the copied source on the copy
    path, the base the case put there when no copy runs."""
    if mutation == "slot_keeps_the_base":
        return rig_base
    if mutation == "slot_takes_the_offset":
        return offset
    if mutation == "copy_size_is_two":
        return struct.unpack("<I", source[:2] + dword(rig_base)[2:])[0]
    return struct.unpack("<I", source)[0]


class Rig:
    """One emulator with the copy hooked; each case re-rolls the bounds, the source
    bytes, the incoming registers and the two sentinels."""

    def __init__(self, exe, mutation=None):
        self.machine = emu.Emu(exe)
        machine = self.machine
        if bytes(machine.read(FUNC, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} is not the {len(STOCK)} bytes the oracle rebuilds")
        machine.hook(COPY, self.on_copy, COPY_STACK)
        self.mutation = mutation
        self.block = machine.alloc(BLOCK_SIZE)
        self.count = machine.alloc(COUNT_SIZE)
        self.base = self.block + BASE_IN_BLOCK
        self.events = ()

    def on_copy(self, machine):
        """The callee: record the ESP it was entered at, the return word it reads and
        the three arguments it was given, then move those bytes as memcpy does."""
        mu = machine.mu
        esp = mu.reg_read(UC_X86_REG_ESP)
        (dst, src, size) = (machine.arg(0), machine.arg(1), machine.arg(2))
        self.events += (("copy", esp - ENTRY_ESP, machine.r32(esp), dst, src, size),)
        mu.mem_write(dst, bytes(machine.read(src, size)))
        return dst

    def run(self, case):
        """(low, high, source, incoming): set the state, call the function with the
        buffer base as its argument, and return what it did and left behind."""
        (low, high, source, incoming) = case
        machine = self.machine
        mu = machine.mu
        self.events = ()
        offset = offset_of(low, high)
        ran = copies(low, high)
        machine.mu.mem_write(self.block, block_image(source, offset, ran))
        machine.mu.mem_write(self.count, pattern(COUNT_SIZE, 9))
        machine.mu.mem_write(ENTRY_ESP - BELOW, pattern(BELOW, 5))
        machine.mu.mem_write(ENTRY_ESP, pattern(ABOVE, 7))
        incoming = dict(incoming, ecx=low, edx=high, esi=self.count)
        machine.call(FUNC, self.base, regs=incoming, limit=CALL_LIMIT)
        return {
            "events": self.events,
            "below": bytes(machine.read(ENTRY_ESP - BELOW, BELOW)),
            "above": bytes(machine.read(ENTRY_ESP, ABOVE)),
            "count": bytes(machine.read(self.count, COUNT_SIZE)),
            "block": bytes(machine.read(self.block, BLOCK_SIZE)),
            "eax": mu.reg_read(UC_X86_REG_EAX),
            "ebx": mu.reg_read(UC_X86_REG_EBX),
            "ecx": mu.reg_read(UC_X86_REG_ECX),
            "edx": mu.reg_read(UC_X86_REG_EDX),
            "esi": mu.reg_read(UC_X86_REG_ESI),
            "edi": mu.reg_read(UC_X86_REG_EDI),
            "ebp": mu.reg_read(UC_X86_REG_EBP),
            "esp": mu.reg_read(UC_X86_REG_ESP),
            "eip": mu.reg_read(UC_X86_REG_EIP),
        }


def incoming_of(index):
    """The registers the case hands the function; ECX, EDX and ESI are decoys the Rig
    replaces with the two bounds and the count slot."""
    return dict(eax=0x30000000 + index, ebx=0x0C000000 + index, ecx=0xAABBCC00 + index,
                edx=0x11220000 + index, esi=0x40000000 + index,
                edi=0x10000000 + index, ebp=0x7FFE0000 + index)


def fixed_cases():
    """(low, high, source, incoming): the two sides of the range test with the value on
    each side, the ADD ECX,0x4 wrap, the offset 0 and the last dword of the block."""
    return [(low, high, source, incoming_of(index))
            for index, (low, high, source) in enumerate(PAIRS)]


def random_case(rng):
    """A pair of bounds and four source bytes: a pair below the test once out of four,
    otherwise an offset inside the block, an edge once out of four times."""
    incoming = dict((register, rng.getrandbits(32)) for register in
                    ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp"))
    source = rng.choice(SOURCES) if rng.randrange(3) == 0 else bytes(
        rng.getrandbits(8) for _ in range(4))
    if rng.randrange(4) == 0:
        low = rng.getrandbits(32)
        while not ((low + 4) & MASK):
            low = rng.getrandbits(32)
        return (low, rng.randrange((low + 4) & MASK), source, incoming)
    low = rng.getrandbits(28)
    limit = BLOCK_SIZE - BASE_IN_BLOCK - 4
    offset = rng.choice((0, 1, limit)) if rng.randrange(4) == 0 else rng.randrange(limit + 1)
    return (low, (low + 4 + offset) & MASK, source, incoming)


def model(case, rig_base, count_at, mutation=None):
    """What the function should do, from the disassembly and the case inputs only: the
    offset goes to *ESI on both paths, the copy runs when EDX is not below ECX + 4 and
    writes its four bytes into the argument slot, and EAX is 1 when those bytes are the
    NGIS id."""
    (low, high, source, incoming) = case
    offset = offset_of(low, high)
    ran = copies(low, high, mutation)
    count = (high - low) & MASK if mutation == "count_is_the_length" else offset
    flag = 1 if ran and struct.unpack("<I", source)[0] == MAGIC else 0
    if mutation == "flag_is_the_range_test":
        flag = 1 if ran else 0
    if mutation == "flag_is_one_on_the_fail_path" and not ran:
        flag = 1
    if mutation == "magic_is_the_reversed_id":
        flag = 1 if ran and struct.unpack("<I", source)[0] == MAGIC_REVERSED else 0
    events = ()
    src = (rig_base + offset) & MASK
    if ran and mutation != "copy_skipped":
        dst = rig_base if mutation == "dst_is_the_buffer_base" else ARG_SLOT
        event_src = rig_base if mutation == "src_is_the_base" else src
        if mutation == "arguments_swapped":
            dst, event_src = event_src, dst
        events += (("copy", 0 if mutation == "copy_esp_is_zero" else COPY_DELTA, SITE,
                    dst, event_src, 1 if mutation == "size_is_one" else 4),)
    site = COPY if mutation == "frame_site_is_the_callee" else SITE
    below = bytearray(pattern(BELOW, 5))
    frame_writes = ((OFF_SAVED_EBP, incoming["ebp"], "saved_ebp_missing", False),
                    (OFF_SITE, site, "call_return_word_missing", True),
                    (OFF_SIZE, 4, "pushed_size_missing", True),
                    (OFF_SRC, src, "pushed_src_missing", True),
                    (OFF_DST, ARG_SLOT, "pushed_dst_missing", True))
    for at, value, defect, pushed in frame_writes:
        if defect == mutation or (pushed and not ran):
            continue
        below[at:at + 4] = dword(value)
    above = bytearray(pattern(ABOVE, 7))
    above[0:4] = dword(emu.RET_MAGIC)
    above[4:8] = dword(slot_after(rig_base, offset, source, mutation) if ran else rig_base)
    if mutation == "return_word_missing":
        above[0:4] = pattern(ABOVE, 7)[0:4]
    if mutation == "above_band_written":
        above[0x20:0x21] = b"\x00"
    count_image = bytearray(pattern(COUNT_SIZE, 9))
    if ran or mutation != "count_not_written_on_the_fail_path":
        count_image[0:4] = dword(count)
    if mutation == "count_band_written":
        count_image[8:9] = b"\x00"
    return {
        "events": events,
        "below": bytes(below),
        "above": bytes(above),
        "count": bytes(count_image),
        "block": block_image(source, offset, ran, mutation),
        "eax": incoming["eax"] if mutation == "eax_is_incoming" else flag,
        "ebx": 0 if mutation == "ebx_is_zero" else incoming["ebx"],
        "ecx": (rig_base if ran else
                low if mutation == "ecx_after_is_the_low_bound" else (low + 4) & MASK),
        "edx": (CLOBBER if mutation == "edx_not_kept" else
                high if mutation == "edx_keeps_the_high_bound" or not ran else ARG_SLOT),
        "esi": 0 if mutation == "esi_not_kept" else count_at,
        "edi": CLOBBER if mutation == "edi_not_kept" else incoming["edi"],
        "ebp": 0 if mutation == "ebp_not_kept" else incoming["ebp"],
        "esp": (ENTRY_ESP + 4 if mutation == "esp_off_by_four" else
                ENTRY_ESP + 8 - 4 * COPY_STACK
                if mutation == "callee_does_not_clean" and ran else ESP_AFTER_RET),
    }


OBSERVABLES = ("events", "below", "above", "count", "block", "eax", "ebx", "ecx",
               "edx", "esi", "edi", "ebp", "esp")

MUTATIONS = ("copy_skipped", "copy_esp_is_zero", "dst_is_the_buffer_base",
             "src_is_the_base", "size_is_one", "arguments_swapped", "range_test_is_signed",
             "range_test_off_by_one", "count_not_written_on_the_fail_path",
             "count_is_the_length", "slot_keeps_the_base", "slot_takes_the_offset",
             "copy_size_is_two", "flag_is_the_range_test", "flag_is_one_on_the_fail_path",
             "magic_is_the_reversed_id", "eax_is_incoming", "ecx_after_is_the_low_bound",
             "esi_not_kept", "ebp_not_kept", "ebx_is_zero", "edi_not_kept", "edx_not_kept",
             "edx_keeps_the_high_bound",
             "saved_ebp_missing", "call_return_word_missing", "return_word_missing",
             "pushed_size_missing", "pushed_src_missing", "pushed_dst_missing",
             "frame_site_is_the_callee", "esp_off_by_four", "callee_does_not_clean",
             "count_band_written", "block_written", "above_band_written")


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if key in ("below", "above", "count", "block"):
        for i in range(min(len(got), len(want))):
            if got[i] != want[i]:
                return (f"first difference at +0x{i:x}: got=0x{got[i]:02x} "
                        f"want=0x{want[i]:02x} (length {len(got)}/{len(want)})")
        return f"length got={len(got)} want={len(want)}"
    if key == "events":
        for i in range(max(len(got), len(want))):
            left = got[i] if i < len(got) else None
            right = want[i] if i < len(want) else None
            if left != right:
                return f"events[{i}]: got={left!r} want={right!r}"
        return f"count got={len(got)} want={len(want)}"
    if isinstance(got, int) and isinstance(want, int):
        return f"got=0x{got:08x} want=0x{want:08x}"
    return f"got={got!r} want={want!r}"


def check(exe, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first difference
    between the run and the model, else None."""
    rig = Rig(str(exe), mutation)
    rng = random.Random(seed)
    cases = fixed_cases()
    cases.extend(random_case(rng) for _ in range(max(0, count - len(cases))))
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model(case, rig.base, rig.count, mutation)
        for key in OBSERVABLES:
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} inputs={case!r} {key}: "
                        f"{describe(key, got[key], want[key])}")
        if got["eip"] != emu.RET_MAGIC:
            return f"case {number} FUN_{FUNC:08x} did not return: eip={got['eip']:08x}"
        if got["esp"] != ESP_AFTER_RET:
            return (f"case {number} FUN_{FUNC:08x} left esp={got['esp']:08x} "
                    f"want={ESP_AFTER_RET:08x}")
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