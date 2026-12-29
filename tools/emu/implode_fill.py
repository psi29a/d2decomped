# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_006B11A0 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python implode_fill.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_006b11a0

`FUN_006B11A0` (0x6b11a0..0x6b120d, 110 bytes) fills a buffer with one byte.  It
takes three stack words and ends in a plain `RET`; both callers clean up with
`ADD ESP,0xc`:

    006b11a0  MOV EDX,dword ptr [ESP + 0x4]    ; the destination
    006b11a4  PUSH EBX
    006b11a5  PUSH ESI
    006b11a6  XOR EBX,EBX                      ; BL = 0
    006b11a8  MOV ESI,dword ptr [ESP + 0x14]   ; the size
    006b11ac  PUSH EDI
    006b11ad  MOV BL,byte ptr [ESP + 0x14]     ; BL = the fill byte
    006b11b1  PUSH EBP
    006b11b2  MOV EBP,ESI
    006b11b4  MOV ECX,EBX
    006b11b6  SHR EBP,0x2                      ; size / 4 dwords
    006b11b9  MOV EAX,EBX
    006b11bb  SHL ECX,0x10
    006b11be  OR EAX,ECX
    006b11c0  SHL EAX,0x8
    006b11c3  OR EAX,ECX
    006b11c5  OR EAX,EBX                       ; EAX = b * 0x01010101
    006b11c7  TEST EBP,EBP
    006b11c9  JZ 0x006b11de                    ; no dwords: skip to the tail
    006b11cb  CMP EBP,0x1
    006b11ce  JA 0x006b11d5
    006b11d0  MOV EBP,0x1                      ; one dword counts as one
    006b11d5  MOV EDI,EDX
    006b11d7  MOV ECX,EBP
    006b11d9  STOSD.REP ES:EDI                 ; the dwords
    006b11db  LEA EDX,[EDX + EBP*0x4]
    006b11de  AND ESI,0x3                      ; the tail bytes
    006b11e1  JZ 0x006b1209
    006b11e3  CMP ESI,0x1
    006b11e6  JA 0x006b11ed
    006b11e8  MOV ESI,0x1                      ; one byte counts as one
    006b11ed  MOV CH,BL                        ; ECX = (b<<8) | b, then
    006b11ef  MOV EDI,EDX
    006b11f1  MOV CL,BL                        ; ECX = (b<<16) | (b<<8) | b
    006b11f3  MOV EAX,ECX
    006b11f5  SHL EAX,0x10
    006b11f8  MOV AX,CX                        ; EAX = b * 0x01010101 again
    006b11fb  MOV ECX,ESI
    006b11fd  SHR ECX,0x2                      ; zero for a tail under four bytes
    006b1200  STOSD.REP ES:EDI                 ; EDI unchanged
    006b1202  MOV ECX,ESI
    006b1204  AND ECX,0x3                      ; the tail count
    006b1207  STOSB.REP ES:EDI                 ; the tail bytes
    006b1209  POP EBP
    006b120a  POP EDI
    006b120b  POP ESI
    006b120c  POP EBX
    006b120d  RET

The fill dword is `b * 0x01010101`, the byte repeated four times, so the dword
loop writes plain bytes and the tail path writes the same byte over the `size & 3`
leftover bytes.  The `STOSD.REP` at `0x6b1200` runs with ECX = `(size & 3) >> 2`,
which is zero for a tail under four bytes, so it stores nothing and the
`MOV ESI,0x1` clamps only feed that empty `STOSD.REP`.  A size of 1, 2 or 3
therefore fills one, two or three bytes.

The four `POP`s restore EBX, ESI, EDI and EBP to the zeros `Emu.call` writes
before the call, so those four registers read back as zero.  EAX holds the fill
dword, ECX holds `b << 16` only for a zero size (the dword loop's `REP STOSD`
consumes it to zero otherwise), EDX moves over the complete dwords only and ESP
is where the call left it.

storm-file.md:438 lists it among the PKWARE implode helpers as "A fill with one
byte, dwords then bytes".  `XrefsTo 0x6b11a0` on 2026-12-22 lists two call
sites, both `ADD ESP,0xc` after the call: `implode_main_loop` (`FUN_006B0A10`,
names.tsv 006b0a10) at `0x6b0a55` pushes a size of `0x800`, a fill byte of zero
(EBX, zeroed at `0x6b0a16`) and the destination `W+0x1fcc`, so it clears the
output buffer before the first block; `FUN_006B1210` (the flush) at `0x6b1262`
pushes `0x802`, zero and ESI, clearing the bytes the flush just wrote while it
keeps the byte at `W+0x27ca` in BL to put back afterwards.

## The oracle

The oracle writes a poisoned buffer, calls `FUN_006B11A0` with the destination,
the fill byte and the size, and compares the whole region, seven registers, ESP
and `EIP == emu.RET_MAGIC`.  The model derives the filled bytes from the three
arguments alone.  Fixed cases cover a zero size, sizes 1 to 7, a size that is a
multiple of four, a large size and the extremes; random cases re-roll the size
and the fill byte.  `--mutation-check` plants twelve defects one at a time and
requires each of them to be caught.  d2d reads the MPQs through StormLib
(`components/mpq`) and carries no counterpart of this fill.
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_EBP, \
    UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EDI, UC_X86_REG_EIP, \
    UC_X86_REG_ESI, UC_X86_REG_ESP

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x6B11A0
NAME = "implode_fill"
REGION = 0x80                                 # the bytes written around the buffer
BUFFER = emu.HEAP + 0x100000                  # the destination
POISON = 0xA7                                 # the fill byte of the region, no zero
LIMIT = 20000
SP_TOP = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_TOP - 16                       # the return word and 3 args
ESP_AFTER_RET = ENTRY_ESP + 4                 # the 4 pushes, popped again before the RET
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")
REGISTER = {"eax": UC_X86_REG_EAX, "ebx": UC_X86_REG_EBX, "ecx": UC_X86_REG_ECX,
            "edx": UC_X86_REG_EDX, "esi": UC_X86_REG_ESI, "edi": UC_X86_REG_EDI,
            "ebp": UC_X86_REG_EBP}
KEYS = ("buffer", "registers", "esp")


def fixed_cases():
    """(the fill byte, the size, a label)."""
    return [
        (0x41, 0, "a zero size"),
        (0x41, 1, "one byte"),
        (0x41, 2, "two bytes"),
        (0x41, 3, "three bytes"),
        (0x41, 4, "one dword"),
        (0x41, 5, "a dword and a byte"),
        (0x41, 6, "a dword and two bytes"),
        (0x41, 7, "a dword and three bytes"),
        (0x41, 8, "two dwords"),
        (0x00, 9, "the fill byte 0"),
        (0xFF, 0x40, "the fill byte 0xff over a whole region"),
        (0x5A, REGION - 1, "one byte short of the region"),
        (0x5A, REGION, "the whole region"),
    ]


def random_case(rng):
    """(the fill byte, the size, a label)."""
    byte = rng.choice([0, 1, 0xFF, 0x80, rng.randrange(256)])
    size = rng.choice([0, 1, 2, 3, 4, 5, 7, 8, rng.randrange(REGION + 1),
                       rng.choice([REGION - 1, REGION])])
    return byte, size, f"a fill of 0x{byte:02x} over {size} bytes"


class Rig:
    """One emulator; every case rewrites the region and calls the function."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)

    def run(self, byte, size):
        machine = self.machine
        machine.mu.mem_write(BUFFER, bytes([POISON]) * REGION)
        machine.call(FUNC, BUFFER, byte, size, limit=LIMIT)
        return {
            "buffer": machine.read(BUFFER, REGION),
            "registers": {name: machine.mu.reg_read(REGISTER[name])
                          for name in REGISTERS},
            "esp": machine.mu.reg_read(UC_X86_REG_ESP),
            "eip": machine.mu.reg_read(UC_X86_REG_EIP),
        }


def fill_word(byte, mutation=None):
    """The dword the loops store: the byte repeated four times."""
    word = (byte * 0x01010101) & 0xFFFFFFFF
    if mutation == "word_missing_the_high_byte":
        word = byte | (byte << 8) | (byte << 16)
    elif mutation == "word_is_the_byte_repeated":
        word = (byte | (byte << 8) | (byte << 16)) & 0xFFFFFFFF
    return word


def model(byte, size, mutation=None):
    """What FUN_006B11A0 should write, from its disassembly.  The expectation is
    built from the three arguments alone."""
    dwords = size >> 2
    if mutation == "a_zero_size_writes_a_dword":
        dwords = max(dwords, 1)
    tail = size & 3
    if mutation == "the_tail_takes_the_whole_size":
        tail = size

    out = bytearray([POISON]) * REGION
    word = fill_word(byte, mutation)
    if mutation == "dword_count_off_by_one":
        dwords = max(dwords - 1, 0)
    if mutation == "tail_dropped":
        tail = 0
    for index in range(dwords):
        struct.pack_into("<I", out, index * 4, word)
    for index in range(tail):
        out[dwords * 4 + index] = byte

    registers = {name: 0 for name in REGISTERS}
    registers.update({"eax": (byte * 0x01010101) & 0xFFFFFFFF,
                      "edx": BUFFER + dwords * 4})
    if not size:
        registers["ecx"] = (byte << 16) & 0xFFFFFFFF
    if mutation == "edx_left_at_the_destination":
        registers["edx"] = BUFFER
    elif mutation == "edx_at_the_size":
        registers["edx"] = BUFFER + size
    elif mutation == "eax_left_as_the_byte":
        registers["eax"] = byte
    elif mutation == "eax_shifted_left":
        registers["eax"] = (byte << 24) & 0xFFFFFFFF
    elif mutation == "ecx_left_at_the_byte":
        registers["ecx"] = byte
    elif mutation == "ecx_kept_over_the_tail":
        registers["ecx"] = (byte << 16) & 0xFFFFFFFF
    return {"buffer": bytes(out), "registers": registers, "esp": ESP_AFTER_RET}


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if isinstance(got, dict):
        for name in want:
            if got[name] != want[name]:
                return f"{name}: got=0x{got[name]:08x} want=0x{want[name]:08x}"
        return "the registers differ but no field does"
    if isinstance(got, (tuple, list)):
        for index in range(max(len(got), len(want))):
            left = got[index] if index < len(got) else None
            right = want[index] if index < len(want) else None
            if left != right:
                return f"record {index}: got={left!r} want={right!r}"
        return "the records agree"
    if isinstance(got, bytes) and isinstance(want, bytes):
        for index in range(max(len(got), len(want))):
            left = got[index] if index < len(got) else None
            right = want[index] if index < len(want) else None
            if left != right:
                return (f"first difference at +0x{index:x}: got=0x{left:02x} "
                        f"want=0x{right:02x} (length {len(got)}/{len(want)})")
        return "the bytes agree"
    return f"got={got!r} want={want!r}"


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rng = random.Random(seed)
    cases = fixed_cases()
    while len(cases) < count:
        cases.append(random_case(rng))
    for number, (byte, size, label) in enumerate(cases):
        got = rig.run(byte, size)
        want = model(byte, size, mutation)
        for key in KEYS:
            if got[key] != want[key]:
                return (f"case {number} ({label}) FUN_{FUNC:08x} {key}: "
                        f"{describe(key, got[key], want[key])}")
        if got["eip"] != emu.RET_MAGIC:
            return f"case {number} ({label}) FUN_{FUNC:08x} did not return: eip={got['eip']:08x}"
    return None


MUTATIONS = (
    "word_missing_the_high_byte", "word_is_the_byte_repeated",
    "dword_count_off_by_one", "a_zero_size_writes_a_dword",
    "the_tail_takes_the_whole_size", "tail_dropped",
    "edx_left_at_the_destination", "edx_at_the_size",
    "eax_left_as_the_byte", "eax_shifted_left", "ecx_left_at_the_byte",
    "ecx_kept_over_the_tail",
)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261222)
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
    rig = Rig(str(exe))
    difference = check(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {max(args.count, len(fixed_cases()))} cases for FUN_{FUNC:08x} ({NAME})")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"  caught: {mutation}")
        print(f"ok: {len(MUTATIONS)} mutations caught for FUN_{FUNC:08x} ({NAME})")


if __name__ == "__main__":
    main()